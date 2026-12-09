import struct
import zlib
from datetime import date

import pytest
from conftest import owner_engine
from sqlalchemy import select

from app import pipeline, research, storage, worker
from app.content import Draft
from app.db import session_scope
from app.llm import Usage
from app.models import UsageRecord
from app.research import ClaimOut, ResearchOut
from app.safety import Flag, Flags

A, B = "dr.a@clinic-a.com", "dr.b@clinic-b.com"
PAGE = "https://www.nhs.uk/conditions/fever-in-children/"
QUOTES = [
    "A high temperature is very common in young children.",
    "Give them plenty of fluids and look out for signs of dehydration.",
    "Call 111 if your child is under 3 months old and has a temperature of 38C or higher.",
    "Keep them at home until their temperature has gone.",
]


def png(size: int = 8) -> bytes:
    """A real, tiny PNG (stands in for the AI illustration)."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    rows = b"".join(b"\x00" + b"\x10\x80\x70" * size for _ in range(size))
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def draft(**changes) -> Draft:
    base = dict(
        title="Fever in young children",
        introduction="Fever is common and usually settles on its own.",
        body="Most fevers are caused by infections.",
        key_takeaways=["Fever is common in young children.", "Offer plenty of fluids.", "Keep your child at home."],
        practical_guidance=["Offer fluids often.", "Let your child rest.", "Check on them at night."],
        warning_signs=["Under 3 months with 38C or higher.", "Signs of dehydration."],
        call_to_action="Worried about a fever? Book a visit.",
        caption="Fever worries every parent. Here is what the guidance says.",
        hashtags=["#fever", "#parenting", "#childhealth", "#pediatrics"],
        used_claims=[1, 2, 3],
    )
    return Draft(**{**base, **changes})


@pytest.fixture
def ai(monkeypatch):
    """Fakes every provider call and the page fetch; rendering is real (Chromium)."""

    class Fake:
        def __init__(self):
            self.claims = [ClaimOut(claim=f"Claim {n}", source_url=PAGE, source_title="NHS", quote=q)
                           for n, q in enumerate(QUOTES, start=1)]  # fmt: skip
            # A quote the page does not contain: must end up unverified and unused.
            self.claims.append(ClaimOut(claim="Invented", source_url=PAGE, source_title="NHS",
                                        quote="Children should always be given antibiotics for a fever."))  # fmt: skip
            self.conflicts = ["NHS and AAP give different temperature thresholds for babies aged 3 to 6 months."]
            self.draft = draft()
            self.flags = [Flag(category="emergency_content", severity="warning", message="Confirm the 111 advice.")]
            self.page = " ".join(QUOTES)
            self.writer_input = ""
            self.fail = False
            self.models: list[tuple[str, str | None]] = []

        def __call__(self, *, system, user, schema, web_domains=None, model=None):
            usage = Usage("fake", "fake-model", 100, 50, 3 if web_domains else 0)
            if self.fail:
                raise RuntimeError("provider exploded")
            if schema is ResearchOut:
                assert web_domains, "research must be restricted to trusted domains"
                self.models.append(("research", model))
                return ResearchOut(summary="Sources agree.", claims=self.claims, conflicts=self.conflicts), usage
            if schema is Flags:
                self.models.append(("safety", model))
                return Flags(flags=self.flags), usage
            if "Translate" in system:
                self.models.append(("translate", model))
                return self.draft.model_copy(update={"title": "چھوٹے بچوں میں بخار"}), usage
            self.models.append(("content", model))
            self.writer_input = user
            return self.draft, usage

    fake = Fake()
    for module in ("research", "content", "safety"):
        monkeypatch.setattr(f"app.{module}.complete_json", fake)
    monkeypatch.setattr("app.research.fetch_page_text", lambda url: f"<p>{fake.page}</p>")
    monkeypatch.setattr("app.design.generate_image", lambda prompt: (png(), Usage("fake", "fake-image", 10, 0, 1)))
    # Run the pipeline in-process instead of through the queue.
    monkeypatch.setattr("app.posts.enqueue", pipeline.run)
    return fake


@pytest.fixture
def doctor(login):
    def _doctor(email: str = A, **profile):
        client = login(email)
        body = {"display_name": "Dr Test", "specialty_code": "pediatrics", "clinic_name": "Sunrise Clinic", **profile}
        assert client.put("/api/v1/profile", json=body).status_code == 200
        return client

    return _doctor


def make_post(client, title="Fever in young children", **body):
    topic = client.post("/api/v1/topics", json={"title": title, "force": True}).json()
    response = client.post("/api/v1/posts", json={"topic_id": topic["id"], **body})
    assert response.status_code == 202, response.text
    return client.get(f"/api/v1/posts/{response.json()['id']}").json()


def test_pipeline_produces_a_reviewable_draft(doctor, ai):
    client = doctor()
    ai.draft = draft(body="Give 5 ml of syrup.")  # trips the dosage rule
    post = make_post(client)

    assert post["status"] == "awaiting_approval" and post["version"]["number"] == 1
    english = post["version"]["content"]["en"]
    assert english["title"] == "Fever in young children"
    assert english["disclaimer"].startswith("General health education")

    # Research: the invented quote is recorded as unverified and never reaches the writer.
    claims = post["research"]["claims"]
    assert [c["verified"] for c in claims] == [True, True, True, True, False]
    assert claims[4]["note"] == "quote was not found on the source page"
    assert "Invented" not in ai.writer_input and "Claim 4" in ai.writer_input
    # References are built from verified claims the writer used, not written by the model.
    assert [r["number"] for r in post["version"]["content"]["references"]] == [1, 2, 3]
    assert all(r["url"] == PAGE for r in post["version"]["content"]["references"])

    # Flags: rule-based, research-based and model-based, most severe first.
    categories = [(f["severity"], f["category"]) for f in post["flags"]]
    assert categories[0] == ("high", "medication_dosage")
    assert ("warning", "conflicting_sources") in categories
    assert ("warning", "emergency_content") in categories
    assert ("info", "unverified_sources") in categories
    # Raised by fixed rules ("Under 3 months..."), independent of the model reviewer.
    assert ("warning", "age_specific_guidance") in categories

    # One real rendered image.
    assert [(a["language"], a["position"]) for a in post["assets"]] == [("en", 1)]
    tenant_id = client.get("/api/v1/auth/me").json()["tenant_id"]
    key = f"{tenant_id}/posts/{post['id']}/{post['version']['id']}/slide-en-1.jpg"
    assert storage.get(key).startswith(b"\xff\xd8\xff")  # JPEG, which Instagram requires

    # The topic is consumed and cannot spawn a second post.
    topic = client.get("/api/v1/topics?status=used").json()[0]
    assert client.post("/api/v1/posts", json={"topic_id": topic["id"]}).status_code == 409


def test_usage_is_metered_per_step(doctor, ai):
    client = doctor()
    make_post(client)
    with session_scope(client.get("/api/v1/auth/me").json()["tenant_id"]) as s:
        records = {r.kind: r for r in s.scalars(select(UsageRecord))}
    assert set(records) == {"research", "content", "safety", "image"}
    assert records["research"].units == 3 and records["image"].units == 1


def test_bilingual_post_renders_single_image_per_language(doctor, ai):
    client = doctor(languages=["en", "ur"], post_formats=["single_image"])
    post = make_post(client)
    assert post["status"] == "awaiting_approval", post["error"]
    assert post["format"] == "single_image"
    assert post["version"]["content"]["ur"]["title"] == "چھوٹے بچوں میں بخار"
    assert [(a["language"], a["position"]) for a in post["assets"]] == [("en", 1), ("ur", 1)]


@pytest.mark.parametrize("bad_format", ["carousel", "text"])
def test_only_single_image_format_is_allowed(doctor, ai, bad_format):
    client = doctor()
    topic = client.post("/api/v1/topics", json={"title": f"Topic for {bad_format}", "force": True}).json()
    response = client.post("/api/v1/posts", json={"topic_id": topic["id"], "format": bad_format})
    assert response.status_code == 422


def test_too_few_verified_claims_stops_for_attention_then_retry(doctor, ai):
    client = doctor()
    ai.page = QUOTES[0]  # only one quote can be confirmed
    post = make_post(client)
    assert post["status"] == "needs_attention" and "Only 1 of 5" in post["error"]
    assert post["version"] is None and len(post["research"]["claims"]) == 5

    ai.page = " ".join(QUOTES)
    assert client.post(f"/api/v1/posts/{post['id']}/retry").status_code == 202
    assert client.get(f"/api/v1/posts/{post['id']}").json()["status"] == "awaiting_approval"
    assert client.post(f"/api/v1/posts/{post['id']}/retry").status_code == 409


def test_provider_failure_marks_the_post_failed(doctor, ai):
    ai.fail = True
    post = make_post(doctor())
    assert post["status"] == "failed" and "provider exploded" in post["error"]


def test_posts_are_private_to_the_tenant(doctor, ai):
    a, b = doctor(A), doctor(B)
    post = make_post(a)
    assert b.get("/api/v1/posts").json() == []
    assert b.get(f"/api/v1/posts/{post['id']}").status_code == 404
    assert b.post(f"/api/v1/posts/{post['id']}/retry").status_code == 404


def test_monthly_post_quota(doctor, ai):
    client = doctor()
    set_limit = "UPDATE subscription_plans SET limits = jsonb_set(limits, '{posts_per_month}', '%s') WHERE code = 'trial'"
    with owner_engine.begin() as connection:
        connection.exec_driver_sql(set_limit % 1)
    try:
        make_post(client)
        topic = client.post("/api/v1/topics", json={"title": "Healthy lunchbox ideas"}).json()
        response = client.post("/api/v1/posts", json={"topic_id": topic["id"]})
        assert response.status_code == 402 and "limit" in response.json()["detail"]
    finally:
        with owner_engine.begin() as connection:
            connection.exec_driver_sql(set_limit % 5)


def test_scheduler_queues_due_calendar_topics_once(doctor, ai, monkeypatch):
    client = doctor()
    client.post("/api/v1/topics", json={"title": "Due today", "scheduled_for": str(date.today())})
    client.post("/api/v1/topics", json={"title": "Not scheduled"})
    queued = []
    monkeypatch.setattr(worker.run_post, "delay", lambda post_id, tenant_id: queued.append(post_id))

    assert worker.queue_due_posts() == 1
    assert worker.queue_due_posts() == 0  # re-running does not duplicate
    posts = client.get("/api/v1/posts").json()
    assert [p["title"] for p in posts] == ["Due today"] and queued == [posts[0]["id"]]


def test_only_trusted_https_sources_are_fetched():
    assert research.is_trusted("https://www.nhs.uk/conditions/fever-in-children/")
    assert research.is_trusted("https://pubmed.ncbi.nlm.nih.gov/12345/")
    assert not research.is_trusted("http://www.nhs.uk/")  # not https
    assert not research.is_trusted("https://nhs.uk.evil.example/")  # look-alike domain
    assert not research.is_trusted("https://169.254.169.254/latest/meta-data/")  # internal address
    with pytest.raises(ValueError, match="trusted"):
        research.fetch_page_text("https://example.com/")


def test_search_tool_citation_markers_are_removed():
    noisy = "Wash for 20 seconds. ([cdc.gov](https://www.cdc.gov/clean-hands/about/index.html)) See [NHS](https://www.nhs.uk/x)."
    assert research.strip_citations(noisy) == "Wash for 20 seconds. See NHS."


def test_quote_matching_ignores_punctuation_and_spacing():
    claim = ClaimOut(claim="c", source_url=PAGE, source_title="t", quote="it’s  “38C or higher” — call 111")
    page = "<p>It&rsquo;s &quot;38C or higher&quot; - call&nbsp;111</p>"
    assert research.normalise(claim.quote) in research.normalise(page)
