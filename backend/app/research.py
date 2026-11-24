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
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import httpx
from pydantic import BaseModel

from app.config import settings
from app.llm import Usage, complete_json

SYSTEM_PROMPT = """You research patient-education topics for a doctor, using only the allowed medical sources.

Search, open the relevant pages, and extract 8 to 12 factual claims that would be useful for the stated audience.
For each claim give:
- the exact URL of the page it comes from,
- the page title,
- a quote copied character-for-character from that page (one or two sentences) that supports the claim.

Rules:
- Never write a quote from memory. If you cannot copy it from the page, leave the claim out.
- Prefer current guidance from WHO, national health services and professional bodies over single studies.
- Cover: what it is, what people can do at home, and the warning signs that need medical care.
- Do not include specific medication doses.
- In `conflicts`, list any points where the sources disagree with each other or where guidance looks outdated.
- `summary` is three or four plain sentences for the doctor on what the sources say."""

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


def research(topic: str, specialty: str, audience: str) -> tuple[ResearchOut, Usage]:
    user = f"Topic: {topic}\nSpecialty: {specialty}\nAudience: {audience}\nCountry: {settings.default_market}"
    found, usage = complete_json(system=SYSTEM_PROMPT, user=user, schema=ResearchOut, web_domains=settings.domains)
    found.summary = strip_citations(found.summary)
    found.conflicts = [strip_citations(c) for c in found.conflicts]
    for claim in found.claims:
        claim.claim = strip_citations(claim.claim)
    return found, usage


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
