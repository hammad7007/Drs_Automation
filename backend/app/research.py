"""Medical research and source verification.

The model searches trusted sources and returns claims, each with a URL and a
verbatim quote. We then fetch every page ourselves and check the quote is really
there. Only claims that pass are given to the content generator; the model's
word is never taken for a citation.
"""
import hashlib
import html
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

import httpx
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.llm import Usage, complete_json
from app.models import ResearchCache

SYSTEM_PROMPT = """You research patient-education topics for a doctor using ONLY the allowed trusted medical sources.

Perform 2 to 3 targeted web searches on the most authoritative pages (WHO, NHS, CDC, AAP, NICE) and extract 5 to 7 high-impact factual claims useful for the stated audience.
For each claim give:
- exact page URL,
- page title,
- verbatim quote copied character-for-character from that page (1-2 sentences) supporting the claim.

Rules:
- Never write a quote from memory. Leave out any claim you cannot copy verbatim from the page.
- Prefer 1–2 comprehensive NHS/WHO/CDC pages rather than opening many repetitive pages.
- Cover: what it is, safe home care, and warning signs needing medical care.
- No specific medication doses.
- `conflicts`: points where sources disagree or guidance looks outdated (empty list if none).
- `summary`: 2-3 crisp plain sentences for the doctor."""

MIN_QUOTE_CHARS = 20
MAX_PAGE_BYTES = 3_000_000


class ClaimOut(BaseModel):
    claim: str
    source_url: str
    source_title: str
    quote: str


class ResearchOut(BaseModel):
    summary: str
    claims: list[ClaimOut]
    conflicts: list[str]


@dataclass
class CheckedClaim:
    claim: str
    quote: str
    source_url: str
    source_title: str
    verified: bool
    note: str | None = None
    page_hash: str | None = None
    fetched_at: datetime | None = None


def strip_citations(text: str) -> str:
    """Removes the inline "([site](url))" markers the search tool adds; sources are stored per claim."""
    text = re.sub(r"\s*\(\[[^\]]*\]\([^)]*\)\)", "", text)
    return re.sub(r"\[([^\]]*)\]\(https?://[^)]*\)", r"\1", text).strip()


def research(topic: str, specialty: str, audience: str, *, model: str | None = None) -> tuple[ResearchOut, Usage]:
    user = f"Topic: {topic}\nSpecialty: {specialty}\nAudience: {audience}\nCountry: {settings.default_market}"
    found, usage = complete_json(
        system=SYSTEM_PROMPT,
        user=user,
        schema=ResearchOut,
        web_domains=settings.domains,
        model=model or settings.openai_fast_model,
    )
    found.summary = strip_citations(found.summary)
    found.conflicts = [strip_citations(c) for c in found.conflicts]
    for claim in found.claims:
        claim.claim = strip_citations(claim.claim)
    return found, usage


def cache_key(topic: str, specialty: str, market: str | None = None) -> str:
    """Deterministic key for public medical research cache (contains zero user/patient data)."""
    normalized = "|".join(
        [
            normalise(topic),
            normalise(specialty or "general"),
            normalise(market or settings.default_market),
        ]
    )
    return hashlib.sha256(normalized.encode()).hexdigest()


def lookup_cache(s: Session, topic: str, specialty: str, market: str | None = None) -> tuple[ResearchOut, list[CheckedClaim], str] | None:
    """Return cached verified public medical claims if fresh, else None."""
    if settings.research_cache_ttl_days <= 0:
        return None
    key = cache_key(topic, specialty, market)
    row = s.scalar(
        select(ResearchCache).where(
            ResearchCache.cache_key == key,
            ResearchCache.expires_at > datetime.now(timezone.utc),
        )
    )
    if row is None or not row.claims:
        return None
    row.hit_count = (row.hit_count or 0) + 1
    checked = [
        CheckedClaim(
            claim=c["claim"],
            quote=c["quote"],
            source_url=c["source_url"],
            source_title=c["source_title"],
            verified=True,
            page_hash=c.get("page_hash"),
            fetched_at=datetime.fromisoformat(c["fetched_at"]) if c.get("fetched_at") else row.created_at,
        )
        for c in row.claims
    ]
    found = ResearchOut(
        summary=row.summary,
        claims=[ClaimOut(claim=c.claim, source_url=c.source_url, source_title=c.source_title, quote=c.quote) for c in checked],
        conflicts=list(row.conflicts or []),
    )
    return found, checked, row.model


def save_cache(
    s: Session,
    topic: str,
    specialty: str,
    found: ResearchOut,
    verified_claims: list[CheckedClaim],
    model: str,
    market: str | None = None,
) -> None:
    """Store verified public medical facts for reuse across doctors on the same topic."""
    if settings.research_cache_ttl_days <= 0 or len(verified_claims) < settings.min_verified_claims:
        return
    key = cache_key(topic, specialty, market)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=settings.research_cache_ttl_days)
    payload = [
        {
            "claim": c.claim,
            "quote": c.quote,
            "source_url": c.source_url,
            "source_title": c.source_title,
            "page_hash": c.page_hash,
            "fetched_at": c.fetched_at.isoformat() if c.fetched_at else now.isoformat(),
        }
        for c in verified_claims
        if c.verified
    ]
    row = s.scalar(select(ResearchCache).where(ResearchCache.cache_key == key))
    if row is None:
        s.add(
            ResearchCache(
                cache_key=key,
                topic=normalise(topic)[:300],
                specialty=normalise(specialty or "general")[:120],
                market=normalise(market or settings.default_market)[:80],
                summary=found.summary,
                conflicts=list(found.conflicts),
                claims=payload,
                model=model,
                expires_at=expires,
            )
        )
    else:
        row.summary = found.summary
        row.conflicts = list(found.conflicts)
        row.claims = payload
        row.model = model
        row.expires_at = expires


def is_trusted(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and any(host == d or host.endswith("." + d) for d in settings.domains)


def normalise(text: str) -> str:
    """Lower-case letters and digits only, so spacing, quotes and dashes cannot cause a miss."""
    return re.sub(r"[^a-z0-9]+", " ", html.unescape(text).lower()).strip()


def fetch_page_text(url: str) -> str:
    """Visible text of a trusted page. Every redirect hop must also be on a trusted domain."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; DocContentResearch/1.0)"}
    with httpx.Client(timeout=20, follow_redirects=False, headers=headers) as client:
        for _ in range(5):
            if not is_trusted(url):
                raise ValueError("source is not on the trusted list")
            response = client.get(url)
            if response.is_redirect:
                url = urljoin(url, response.headers["location"])
                continue
            response.raise_for_status()
            if "html" not in response.headers.get("content-type", ""):
                raise ValueError("source is not a web page")
            if len(response.content) > MAX_PAGE_BYTES:
                raise ValueError("source page is too large")
            body = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", response.text)
            return re.sub(r"<[^>]+>", " ", body)
    raise ValueError("too many redirects")


def verify(claims: list[ClaimOut]) -> list[CheckedClaim]:
    pages: dict[str, tuple[str, str] | str] = {}  # url -> (normalised text, hash) or an error message
    checked = []
    for claim in claims:
        url = claim.source_url
        if url not in pages:
            try:
                text = fetch_page_text(url)
                pages[url] = (normalise(text), hashlib.sha256(text.encode()).hexdigest())
            except (httpx.HTTPError, ValueError) as error:
                pages[url] = f"could not read the source: {error}"[:300]
        page = pages[url]
        result = CheckedClaim(claim.claim, claim.quote, url, claim.source_title, verified=False)
        quote = normalise(claim.quote)
        if isinstance(page, str):
            result.note = page
        else:
            result.page_hash, result.fetched_at = page[1], datetime.now(timezone.utc)
            if len(quote) < MIN_QUOTE_CHARS:
                result.note = "quote is too short to verify"
            elif quote in page[0]:
                result.verified = True
            else:
                result.note = "quote was not found on the source page"
        checked.append(result)
    return checked
