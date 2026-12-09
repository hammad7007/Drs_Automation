from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from app.db import session_scope
from app.llm import Usage
from app.models import UsageRecord
from app.topics import POSTING_DAYS, TopicIdea, TopicIdeas

A, B = "dr.a@clinic-a.com", "dr.b@clinic-b.com"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
PDF = b"%PDF-1.7\n%fake body\n"


@pytest.fixture
def doctor(login):
    """A logged-in doctor with a profile."""

    def _doctor(email: str = A, **profile):
        client = login(email)
        body = {"display_name": "Dr Test", "specialty_code": "pediatrics", **profile}
        assert client.put("/api/v1/profile", json=body).status_code == 200
        return client

    return _doctor


@pytest.fixture
def ai(monkeypatch):
    """Replaces the provider call; `ai.titles` is what the model 'returns'."""

    class Fake:
        def __init__(self):
            self.titles: list[str] = []
            self.calls: list[str] = []

        def __call__(self, *, system, user, schema, model=None):
            self.calls.append(user)
            ideas = [TopicIdea(title=t, rationale="because") for t in self.titles]
            return TopicIdeas(topics=ideas), Usage("fake", "fake-model", 100, 50)

    fake = Fake()
    monkeypatch.setattr("app.topics.complete_json", fake)
    return fake


def next_month() -> str:
    first = (date.today().replace(day=1) + timedelta(days=32)).replace(day=1)
    return first.strftime("%Y-%m")


# --- profile, branding, uploads ---------------------------------------------------


def test_onboarding_profile_round_trip(doctor):
    client = doctor(
        clinic_name="Sunrise Clinic",
        languages=["en", "ur"],
        posts_per_week=5,
        post_formats=["single_image"],
        platforms=["facebook", "instagram"],
        topics_to_avoid="vaccination schedules",
        onboarding_completed=True,
    )
    profile = client.get("/api/v1/profile").json()
    assert profile["languages"] == ["en", "ur"]
    assert profile["posts_per_week"] == 5
    assert profile["post_formats"] == ["single_image"]
    assert profile["platforms"] == ["facebook", "instagram"]
    assert profile["onboarding_completed"] is True
    assert client.get("/api/v1/options").json()["post_formats"] == ["single_image"]
    assert "pediatrics" in [s["code"] for s in client.get("/api/v1/options").json()["specialties"]]


@pytest.mark.parametrize(
    "bad",
    [
        {"languages": ["xx"]},
        {"post_formats": ["hologram"]},
        {"post_formats": ["carousel"]},
        {"post_formats": ["text"]},
        {"platforms": ["myspace"]},
        {"posts_per_week": 9},
    ],
)
def test_profile_rejects_unknown_choices(login, bad):
    assert login(A).put("/api/v1/profile", json={"display_name": "Dr A", **bad}).status_code == 422


def test_branding_defaults_update_and_logo(doctor):
    client = doctor()
    branding = client.get("/api/v1/branding").json()
    assert branding["primary_color"] == "#0F766E" and branding["logo_url"] is None

    update = {**{k: branding[k] for k in ("secondary_color", "accent_color", "body_font")},
              "primary_color": "#112233", "heading_font": "Poppins"}  # fmt: skip
    assert client.put("/api/v1/branding", json=update).json()["primary_color"] == "#112233"
    assert client.put("/api/v1/branding", json={**update, "primary_color": "red"}).status_code == 422
    assert client.put("/api/v1/branding", json={**update, "heading_font": "Comic Sans"}).status_code == 422

    logo = client.post("/api/v1/branding/logo", files={"file": ("logo.png", PNG, "image/png")})
    assert logo.status_code == 200 and "/logo/" in logo.json()["logo_url"]


def test_uploads_are_typed_by_content_not_filename(doctor):
    client = doctor()
    # An executable renamed to .png, and a PDF sent as a logo.
    fake = client.post("/api/v1/branding/logo", files={"file": ("logo.png", b"MZ\x90\x00\x03", "image/png")})
    assert fake.status_code == 415
    assert client.post("/api/v1/branding/logo", files={"file": ("a.png", PDF, "image/png")}).status_code == 415
    exe = client.post(
        "/api/v1/knowledge", data={"kind": "medical_document"}, files={"file": ("a.pdf", b"MZ\x90\x00\x03", "application/pdf")}
    )
    assert exe.status_code == 415


def test_knowledge_documents_are_private_to_the_tenant(doctor):
    a, b = doctor(A), doctor(B)
    created = a.post(
        "/api/v1/knowledge", data={"kind": "previous_post"}, files={"file": ("old post.pdf", PDF, "application/pdf")}
    )
    assert created.status_code == 201
    doc = created.json()
    assert doc["content_type"] == "application/pdf" and doc["size_bytes"] == len(PDF)

    assert [d["id"] for d in a.get("/api/v1/knowledge").json()] == [doc["id"]]
    assert b.get("/api/v1/knowledge").json() == []
    assert b.delete(f"/api/v1/knowledge/{doc['id']}").status_code == 404
    assert a.delete(f"/api/v1/knowledge/{doc['id']}").status_code == 204
    assert a.get("/api/v1/knowledge").json() == []


def test_profile_is_required_before_other_features(login):
    client = login(A)
    assert client.get("/api/v1/branding").status_code == 409
    assert client.get("/api/v1/topics").status_code == 409


# --- topics -----------------------------------------------------------------------


def test_manual_topics_and_duplicate_prevention(doctor):
    client = doctor()
    first = client.post("/api/v1/topics", json={"title": "Managing fever in young children"})
    assert first.status_code == 201 and first.json()["status"] == "accepted"

    duplicate = client.post("/api/v1/topics", json={"title": "Managing fever in young children!"})
    assert duplicate.status_code == 409 and "Managing fever" in duplicate.json()["detail"]
    forced = client.post("/api/v1/topics", json={"title": "Managing fever in young children!", "force": True})
    assert forced.status_code == 201
    assert client.post("/api/v1/topics", json={"title": "Healthy lunchbox ideas"}).status_code == 201


def test_topics_are_private_to_the_tenant(doctor):
    a, b = doctor(A), doctor(B)
    topic = a.post("/api/v1/topics", json={"title": "Managing fever in young children"}).json()
    assert b.get("/api/v1/topics").json() == []
    assert b.patch(f"/api/v1/topics/{topic['id']}", json={"title": "hacked"}).status_code == 404
    assert b.delete(f"/api/v1/topics/{topic['id']}").status_code == 404
    # The same title is not a duplicate for a different doctor.
    assert b.post("/api/v1/topics", json={"title": "Managing fever in young children"}).status_code == 201


def test_scheduling_one_topic_per_day(doctor):
    client = doctor()
    day = str(date.today() + timedelta(days=3))
    one = client.post("/api/v1/topics", json={"title": "Managing fever in young children", "scheduled_for": day}).json()
    two = client.post("/api/v1/topics", json={"title": "Healthy lunchbox ideas"}).json()

    assert client.patch(f"/api/v1/topics/{two['id']}", json={"scheduled_for": day}).status_code == 409
    yesterday = str(date.today() - timedelta(days=1))
    assert client.patch(f"/api/v1/topics/{two['id']}", json={"scheduled_for": yesterday}).status_code == 422

    assert client.patch(f"/api/v1/topics/{one['id']}", json={"scheduled_for": None}).json()["scheduled_for"] is None
    assert client.patch(f"/api/v1/topics/{two['id']}", json={"scheduled_for": day}).json()["scheduled_for"] == day
    assert [t["id"] for t in client.get(f"/api/v1/topics?month={day[:7]}").json()] == [two["id"]]


def test_ai_suggestions_accept_reject_and_usage(doctor, ai):
    client = doctor(topics_to_avoid="vaccination schedules")
    client.post("/api/v1/topics", json={"title": "Managing fever in young children"})
    ai.titles = ["Managing fever in young children", "Signs of dehydration in toddlers", "Safe sleep for newborns"]

    suggested = client.post("/api/v1/topics/suggest", json={"count": 3}).json()
    # The one that repeats existing history is dropped.
    assert [t["title"] for t in suggested] == ["Signs of dehydration in toddlers", "Safe sleep for newborns"]
    assert all(t["status"] == "suggested" and t["source"] == "ai" for t in suggested)
    # The doctor's preferences and history reach the model.
    assert "vaccination schedules" in ai.calls[0] and "Managing fever in young children" in ai.calls[0]

    accepted = client.post(f"/api/v1/topics/{suggested[0]['id']}/accept").json()
    rejected = client.post(f"/api/v1/topics/{suggested[1]['id']}/reject").json()
    assert (accepted["status"], rejected["status"]) == ("accepted", "rejected")
    assert client.post(f"/api/v1/topics/{suggested[0]['id']}/reject").status_code == 409
    assert len(client.get("/api/v1/topics?status=suggested").json()) == 0

    tenant_id = client.get("/api/v1/auth/me").json()["tenant_id"]
    with session_scope(tenant_id) as s:
        record = s.scalars(select(UsageRecord)).one()
        assert (record.kind, record.model, record.input_tokens, record.output_tokens) == (
            "topic_ideas", "fake-model", 100, 50,
        )  # fmt: skip


def test_calendar_fills_free_posting_days(doctor, ai):
    client = doctor(posts_per_week=2)
    month = next_month()
    year, number = int(month[:4]), int(month[5:])
    expected = [
        d for d in (date(year, number, 1) + timedelta(days=n) for n in range(31))
        if d.month == number and d.weekday() in POSTING_DAYS[2]
    ]  # fmt: skip
    # One posting day is already taken by the doctor.
    client.post("/api/v1/topics", json={"title": "Doctor's own topic", "scheduled_for": str(expected[0])})
    subjects = ["asthma", "eczema", "teething", "allergies", "nutrition", "sleep", "vision", "hearing", "posture", "hygiene"]
    ai.titles = [f"A parent guide to {s}" for s in subjects]

    created = client.post("/api/v1/topics/calendar", json={"month": month}).json()
    assert [t["scheduled_for"] for t in created] == [str(d) for d in expected[1:]]
    assert all(t["status"] == "accepted" and t["source"] == "calendar" for t in created)
    # Nothing left to fill.
    assert client.post("/api/v1/topics/calendar", json={"month": month}).status_code == 409


def test_ai_is_unavailable_without_a_provider_key(doctor):
    response = doctor().post("/api/v1/topics/suggest", json={"count": 3})
    assert response.status_code == 503 and "OPENAI_API_KEY" in response.json()["detail"]


def test_ai_requests_are_limited_per_day(doctor, ai):
    client = doctor()
    ai.titles = []
    statuses = [client.post("/api/v1/topics/suggest", json={"count": 1}).status_code for _ in range(6)]
    assert statuses == [200] * 5 + [429]
    with session_scope(client.get("/api/v1/auth/me").json()["tenant_id"]) as s:
        assert s.scalar(select(func.count()).select_from(UsageRecord)) == 5
