import pytest
from conftest import owner_engine
from sqlalchemy import select
from test_phase3 import ai, doctor, draft, make_post, png  # noqa: F401  (fixtures and helpers)

from app import pipeline, worker
from app.db import session_scope
from app.feedback import Revision
from app.llm import Usage
from app.models import ResearchSession, UsageRecord
from app.topics import TopicIdea, TopicIdeas

A, B = "dr.a@clinic-a.com", "dr.b@clinic-b.com"
API = "/api/v1/posts"


@pytest.fixture
def reviser(monkeypatch, ai):  # noqa: F811
    """Fakes the feedback model and runs revisions in-process. Set attributes to shape its answer."""

    class Fake:
        def __init__(self):
            self.draft = draft(caption="A simpler caption.")
            self.summary = "Simplified the wording."
            self.regenerate_image = False
            self.image_instruction = ""
            self.languages = ["en"]
            self.new_topic = ""
            self.could_not_do = ""
            self.fail = False
            self.seen = ""
            self.images = []

        def __call__(self, *, system, user, schema, web_domains=None, model=None):
            assert schema is Revision
            self.last_model = model
            if self.fail:
                raise RuntimeError("reviser exploded")
            self.seen = user
            return Revision(
                draft=self.draft, summary=self.summary, regenerate_image=self.regenerate_image,
                image_instruction=self.image_instruction, languages=self.languages, new_topic=self.new_topic,
                could_not_do=self.could_not_do,
            ), Usage("fake", "fake-model", 10, 10)  # fmt: skip

    fake = Fake()
    monkeypatch.setattr("app.feedback.complete_json", fake)
    monkeypatch.setattr("app.posts.enqueue_revision", pipeline.revise)

    def image(prompt):
        fake.images.append(prompt)
        return png(), Usage("fake", "fake-image", 10, 0, 1)

    monkeypatch.setattr("app.design.generate_image", image)
    return fake


def detail(client, post, **params):
    return client.get(f"{API}/{post['id']}", params=params).json()


def test_approve_is_explicit_and_once(doctor, ai):  # noqa: F811
    client = doctor()
    post = make_post(client)
    assert [h["approval"] for h in post["history"]] == ["pending"]

    assert client.post(f"{API}/{post['id']}/approve").json()["status"] == "approved"
    assert detail(client, post)["version"]["approval"] == "approved"
    assert client.post(f"{API}/{post['id']}/approve").status_code == 409


def test_staff_cannot_approve(doctor, ai):  # noqa: F811
    client = doctor()
    post = make_post(client)
    with owner_engine.begin() as connection:
        connection.exec_driver_sql("UPDATE users SET role = 'staff'")
    assert client.post(f"{API}/{post['id']}/approve").status_code == 403
    assert detail(client, post)["status"] == "awaiting_approval"


def test_editing_approved_content_resets_approval(doctor, ai):  # noqa: F811
    client = doctor()
    post = make_post(client)
    client.post(f"{API}/{post['id']}/approve")

    edited = client.put(f"{API}/{post['id']}/caption", json={"language": "en", "caption": "My own words."})
    assert edited.status_code == 200 and edited.json()["status"] == "awaiting_approval"

    now = detail(client, post)
    assert now["version"]["number"] == 2 and now["version"]["created_by"] == "doctor"
    assert now["version"]["content"]["en"]["caption"] == "My own words."
    # The approval stayed with version 1 and is void; version 2 needs its own.
    assert [(h["number"], h["approval"]) for h in now["history"]] == [(1, "superseded"), (2, "pending")]
    assert len(now["assets"]) == 1  # images are reused, not regenerated
    # Version 1 is still there, unchanged.
    assert detail(client, post, version=1)["version"]["content"]["en"]["caption"].startswith("Fever worries")

    assert client.post(f"{API}/{post['id']}/approve").json()["status"] == "approved"
    assert detail(client, post)["history"][1]["approval"] == "approved"


def test_doctor_edit_with_a_dose_is_flagged(doctor, ai):  # noqa: F811
    client = doctor()
    post = make_post(client)
    client.put(f"{API}/{post['id']}/caption", json={"language": "en", "caption": "Give 250 mg twice a day."})
    assert ("high", "medication_dosage") in [(f["severity"], f["category"]) for f in detail(client, post)["flags"]]
    assert client.put(f"{API}/{post['id']}/caption", json={"language": "fr", "caption": "x"}).status_code == 422


def test_plain_language_feedback_produces_a_new_version(doctor, reviser):
    client = doctor()
    post = make_post(client)
    response = client.post(f"{API}/{post['id']}/feedback", json={"text": "Make it simpler for parents."})
    assert response.status_code == 202

    now = detail(client, post)
    assert now["status"] == "awaiting_approval" and now["version"]["number"] == 2
    assert now["version"]["content"]["en"]["caption"] == "A simpler caption."
    first, second = now["history"]
    assert (first["approval"], second["approval"]) == ("changes_requested", "pending")
    assert first["feedback"] == [
        {"kind": "changes", "text": "Make it simpler for parents.", "response": "Simplified the wording."}
    ]
    # The reviser saw the request and only the verified claims.
    assert "Make it simpler for parents." in reviser.seen and "Claim 4" in reviser.seen
    assert "Invented" not in reviser.seen
    # The picture was kept: one image for the first draft, none for the revision.
    assert len(reviser.images) == 1

    with session_scope(client.get("/api/v1/auth/me").json()["tenant_id"]) as s:
        assert "revision" in {r.kind for r in s.scalars(select(UsageRecord))}


def test_feedback_on_an_approved_post_withdraws_approval(doctor, reviser):
    client = doctor()
    post = make_post(client)
    client.post(f"{API}/{post['id']}/approve")
    client.post(f"{API}/{post['id']}/feedback", json={"text": "Make it more professional."})
    now = detail(client, post)
    assert now["status"] == "awaiting_approval"
    assert [h["approval"] for h in now["history"]] == ["changes_requested", "pending"]


def test_feedback_can_add_urdu_and_change_the_image(doctor, reviser):
    client = doctor()
    post = make_post(client)
    reviser.languages = ["en", "ur", "klingon"]  # unsupported codes from the model are dropped
    reviser.regenerate_image = True
    reviser.image_instruction = "a mother taking a child's temperature"
    client.post(f"{API}/{post['id']}/feedback", json={"text": "Use Urdu as well and change the image."})

    now = detail(client, post)
    assert now["languages"] == ["en", "ur"] and "ur" in now["version"]["content"]
    assert [(a["language"], a["position"]) for a in now["assets"]] == [("en", 1), ("ur", 1)]
    assert len(reviser.images) == 2 and "a mother taking a child's temperature" in reviser.images[1]


def test_feedback_that_needs_unverified_facts_is_reported_not_applied(doctor, reviser):
    client = doctor()
    post = make_post(client)
    reviser.could_not_do = "I did not add a paracetamol dose: the verified sources do not give one."
    client.post(f"{API}/{post['id']}/feedback", json={"text": "Add the paracetamol dose."})
    notes = [f["message"] for f in detail(client, post)["flags"] if f["category"] == "feedback_note"]
    assert notes == ["I did not add a paracetamol dose: the verified sources do not give one."]


def test_feedback_asking_for_a_new_topic_researches_again(doctor, reviser):
    client = doctor()
    post = make_post(client)
    reviser.new_topic = "Teething: what is normal"
    client.post(f"{API}/{post['id']}/feedback", json={"text": "Change the topic to teething."})

    now = detail(client, post)
    assert now["title"] == "Teething: what is normal" and now["status"] == "awaiting_approval"
    assert now["version"]["number"] == 2
    with session_scope(client.get("/api/v1/auth/me").json()["tenant_id"]) as s:
        assert len(s.scalars(select(ResearchSession)).all()) == 2


def test_failed_revision_leaves_the_previous_version_in_place(doctor, reviser):
    client = doctor()
    post = make_post(client)
    reviser.fail = True
    client.post(f"{API}/{post['id']}/feedback", json={"text": "Make it shorter."})

    now = detail(client, post)
    assert now["status"] == "awaiting_approval" and "could not be applied" in now["error"]
    assert now["version"]["number"] == 1 and now["version"]["approval"] == "pending"
    # It can still be approved as it was.
    assert client.post(f"{API}/{post['id']}/approve").json()["status"] == "approved"


def test_revisions_per_post_are_limited(doctor, reviser):
    client = doctor()
    post = make_post(client)
    for _ in range(2):
        assert client.post(f"{API}/{post['id']}/feedback", json={"text": "Make it shorter."}).status_code == 202
    assert client.post(f"{API}/{post['id']}/feedback", json={"text": "Make it shorter."}).status_code == 429


def test_reject_is_final(doctor, ai):  # noqa: F811
    client = doctor()
    post = make_post(client)
    assert client.post(f"{API}/{post['id']}/reject", json={"reason": "Not relevant this month"}).json()["status"] == "rejected"
    now = detail(client, post)
    assert now["history"][0]["approval"] == "rejected"
    assert now["history"][0]["feedback"][0]["text"] == "Not relevant this month"
    assert client.post(f"{API}/{post['id']}/approve").status_code == 409
    assert client.post(f"{API}/{post['id']}/feedback", json={"text": "Make it shorter."}).status_code == 409


def test_other_tenants_cannot_review(doctor, ai):  # noqa: F811
    a, b = doctor(A), doctor(B)
    post = make_post(a)
    for action, body in (("approve", None), ("reject", {}), ("feedback", {"text": "hello there"})):
        assert b.post(f"{API}/{post['id']}/{action}", json=body).status_code == 404
    assert b.put(f"{API}/{post['id']}/caption", json={"language": "en", "caption": "x"}).status_code == 404
    assert detail(a, post)["status"] == "awaiting_approval"


def test_notifications_for_drafts_and_failures(doctor, ai):  # noqa: F811
    a, b = doctor(A), doctor(B)
    make_post(a)
    ai.fail = True
    make_post(a, title="Healthy lunchbox ideas")

    inbox = a.get("/api/v1/notifications").json()
    assert inbox["unread"] == 2
    assert {n["kind"] for n in inbox["items"]} == {"draft_ready", "failed"}
    assert b.get("/api/v1/notifications").json() == {"unread": 0, "items": []}

    assert a.post("/api/v1/notifications/read").status_code == 204
    assert a.get("/api/v1/notifications").json()["unread"] == 0


def test_daily_topic_suggestions_respect_the_pause_setting(doctor, monkeypatch):
    active, paused = doctor(A, onboarding_completed=True), doctor(B, onboarding_completed=True, auto_suggest_paused=True)
    ideas = TopicIdeas(topics=[TopicIdea(title=t, rationale="r") for t in ("Safe sleep", "Sun safety", "First foods")])
    monkeypatch.setattr("app.topics.complete_json", lambda **_: (ideas, Usage("fake", "fake-model", 1, 1)))

    assert worker.suggest_daily_topics() == 1
    assert len(active.get("/api/v1/topics?status=suggested").json()) == 3
    assert paused.get("/api/v1/topics?status=suggested").json() == []
    assert active.get("/api/v1/notifications").json()["items"][0]["kind"] == "topics_suggested"
    # Already has three waiting: nothing more is generated.
    assert worker.suggest_daily_topics() == 0
