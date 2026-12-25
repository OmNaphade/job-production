"""Durable email digest dispatch through Resend."""

import html
import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import requests

from .config import env
from .repository import ClaimedNotificationDigest, PostgresRepository

log = logging.getLogger(__name__)
RESEND_EMAILS_URL = "https://api.resend.com/emails"


class NotificationConfigurationError(RuntimeError):
    """Required email provider configuration is missing."""


@dataclass(frozen=True)
class DigestSendResult:
    provider_message_id: str


class ResendMailer:
    def __init__(self, api_key: str, from_email: str, *, timeout: float = 15) -> None:
        if not api_key.strip() or not from_email.strip():
            raise NotificationConfigurationError("RESEND_API_KEY and JOB_ALERT_FROM_EMAIL are required")
        self.api_key = api_key
        self.from_email = from_email
        self.timeout = timeout

    @classmethod
    def from_env(cls) -> "ResendMailer":
        return cls(env("RESEND_API_KEY") or "", env("JOB_ALERT_FROM_EMAIL") or "")

    def send_digest(self, digest: ClaimedNotificationDigest, *, site_url: str) -> DigestSendResult:
        if not digest.recipient:
            raise ValueError("recipient_missing")
        if not digest.items:
            raise ValueError("empty_digest")
        site = site_url.rstrip("/")
        rows: list[str] = []
        plain: list[str] = []
        for item in digest.items:
            payload = item.payload
            title = _plain(payload.get("title"), "Job opening")
            company = _plain(payload.get("company"), "Unknown company")
            location = _plain(payload.get("location"), "Location not provided")
            score = int(payload.get("score", 0))
            link = _safe_link(payload.get("url"))
            posting_link = (
                "<p><a href=\"" + html.escape(link, quote=True) + "\">View posting</a></p>"
                if link else "<p>Application link unavailable.</p>"
            )
            reasons = payload.get("reasons", [])
            reason_text = "; ".join(_plain(reason, "") for reason in reasons if isinstance(reason, str))
            rows.append(
                "<li><h2>" + html.escape(title) + "</h2><p><strong>" + html.escape(company)
                + "</strong> · " + html.escape(location) + " · Match score: " + str(score)
                + "</p><p>" + html.escape(reason_text) + "</p>" + posting_link + "</li>"
            )
            item_text = f"{title} — {company} — {location} — {score}/100\n{reason_text}"
            plain.append(item_text + (f"\n{link}" if link else ""))
        count = len(digest.items)
        response = requests.post(
            RESEND_EMAILS_URL,
            headers={"Authorization": f"Bearer {self.api_key}", "Idempotency-Key": digest.idempotency_key},
            json={
                "from": self.from_email,
                "to": [digest.recipient],
                "subject": f"Your Job Alert digest: {count} new match{'es' if count != 1 else ''}",
                "html": "<main><h1>Your matched jobs</h1><ul>" + "".join(rows)
                + "</ul><p><a href=\"" + html.escape(site + "/notifications", quote=True)
                + "\">Manage email settings</a></p></main>",
                "text": "Your matched jobs\n\n" + "\n\n".join(plain)
                + f"\n\nManage email settings: {site}/notifications",
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        data: Any = response.json()
        message_id = data.get("id") if isinstance(data, dict) else None
        if not isinstance(message_id, str) or not message_id:
            raise ValueError("provider_response_missing_id")
        return DigestSendResult(message_id)


@dataclass(frozen=True)
class DispatchResult:
    claimed: int
    accepted: int
    failed: int


class NotificationDispatcher:
    def __init__(self, repository: PostgresRepository, mailer: ResendMailer, *, site_url: str) -> None:
        parsed = urlparse(site_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise NotificationConfigurationError("JOB_ALERT_SITE_URL must be an absolute HTTP(S) URL")
        self.repository = repository
        self.mailer = mailer
        self.site_url = site_url.rstrip("/")

    def run_once(self, *, limit: int = 100) -> DispatchResult:
        if limit < 1 or limit > 1_000:
            raise ValueError("limit must be between 1 and 1000")
        claimed = accepted = failed = 0
        for _ in range(limit):
            digest = self.repository.claim_notification_digest()
            if digest is None:
                break
            claimed += 1
            try:
                result = self.mailer.send_digest(digest, site_url=self.site_url)
            except Exception as exc:
                category = _error_category(exc)
                self.repository.finish_notification_digest(
                    digest.batch_id, attempt_count=digest.attempt_count, accepted=False,
                    provider="resend", error_category=category,
                )
                failed += 1
                log.warning("notification digest %s failed (%s)", digest.batch_id, category)
                continue
            finalized = self.repository.finish_notification_digest(
                digest.batch_id, attempt_count=digest.attempt_count, accepted=True,
                provider="resend", provider_message_id=result.provider_message_id,
            )
            if finalized:
                accepted += 1
            else:
                # The lease expired while the provider request was in flight. Resend idempotency
                # protects the retry; the newer lease owner records the final provider result.
                failed += 1
        return DispatchResult(claimed, accepted, failed)


def _plain(value: Any, fallback: str) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else fallback


def _safe_link(value: Any) -> str | None:
    candidate = _plain(value, "")
    parsed = urlparse(candidate)
    return candidate if parsed.scheme in {"http", "https"} and parsed.netloc else None


def _error_category(error: Exception) -> str:
    if isinstance(error, ValueError):
        return str(error)[:80]
    if isinstance(error, requests.Timeout):
        return "provider_timeout"
    if isinstance(error, requests.HTTPError):
        status = error.response.status_code if error.response is not None else 0
        return "provider_rate_limited" if status == 429 else f"provider_http_{status}"
    if isinstance(error, requests.RequestException):
        return "provider_network_error"
    return "provider_dispatch_error"
