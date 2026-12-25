import requests

from jobalert.notifications import NotificationDispatcher, ResendMailer
from jobalert.repository import ClaimedNotificationDigest, NotificationDigestItem


class Response:
    def raise_for_status(self):
        return None

    def json(self):
        return {"id": "re_test123"}


class Repository:
    def __init__(self, digest):
        self.digest = digest
        self.finished = []

    def claim_notification_digest(self):
        digest, self.digest = self.digest, None
        return digest

    def finish_notification_digest(self, batch_id, **kwargs):
        self.finished.append((batch_id, kwargs))
        return True


def make_digest():
    return ClaimedNotificationDigest(
        "batch-id", "digest:stable-key", 2, "person@example.test",
        (NotificationDigestItem("outbox-id", {
            "title": "Python <Engineer>", "company": "A & B", "location": "Pune",
            "url": "https://jobs.example/python", "score": 92,
            "reasons": ["Python matches.", "FastAPI matches."],
        }),),
    )


def test_resend_request_uses_stable_idempotency_and_escapes_job_content(monkeypatch):
    requests_seen = []
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: (requests_seen.append((args, kwargs)) or Response()))
    mailer = ResendMailer("key", "Job Alert <jobs@example.test>")

    result = mailer.send_digest(make_digest(), site_url="https://jobs.example")

    args, kwargs = requests_seen[0]
    assert args[0] == "https://api.resend.com/emails"
    assert kwargs["headers"]["Idempotency-Key"] == "digest:stable-key"
    assert result.provider_message_id == "re_test123"
    assert "Python &lt;Engineer&gt;" in kwargs["json"]["html"]
    assert "A &amp; B" in kwargs["json"]["html"]


def test_dispatcher_records_accepted_result_without_exposing_error_details(monkeypatch):
    repository = Repository(make_digest())
    mailer = ResendMailer("key", "jobs@example.test")
    monkeypatch.setattr(mailer, "send_digest", lambda digest, *, site_url: type("Sent", (), {"provider_message_id": "re_ok"})())

    result = NotificationDispatcher(repository, mailer, site_url="https://jobs.example").run_once()

    assert (result.claimed, result.accepted, result.failed) == (1, 1, 0)
    assert repository.finished[0][1]["accepted"] is True
    assert repository.finished[0][1]["provider_message_id"] == "re_ok"


def test_dispatcher_retries_provider_failures_with_a_category(monkeypatch):
    repository = Repository(make_digest())
    mailer = ResendMailer("key", "jobs@example.test")

    def fail(*args, **kwargs):
        raise requests.Timeout("sensitive provider response")

    monkeypatch.setattr(mailer, "send_digest", fail)
    result = NotificationDispatcher(repository, mailer, site_url="https://jobs.example").run_once()

    assert (result.claimed, result.accepted, result.failed) == (1, 0, 1)
    assert repository.finished[0][1]["accepted"] is False
    assert repository.finished[0][1]["error_category"] == "provider_timeout"
