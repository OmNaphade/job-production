import html
import logging
import time
from collections.abc import Iterator
from datetime import UTC, datetime

import requests

from .models import Job

log = logging.getLogger(__name__)

_API = "https://api.telegram.org/bot{token}/{method}"
_MAX_LEN = 3900  # Telegram's hard limit is 4096; leave headroom for the header.

_SOURCE_LABELS = {
    "linkedin": "LinkedIn", "naukri": "Naukri", "indeed": "Indeed", "foundit": "Foundit", "unstop": "Unstop",
    "adzuna": "Adzuna", "jooble": "Jooble", "greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby",
    "weworkremotely": "WeWorkRemotely", "himalayas": "Himalayas", "remotive": "Remotive",
    "remoteok": "RemoteOK", "arbeitnow": "Arbeitnow", "jobspresso": "Jobspresso", "nodesk": "NoDesk",
    "telegram": "Telegram",
}
_SHOW_DETAIL = {"greenhouse", "lever", "ashby", "telegram"}


def source_label(source: str) -> str:
    base, _, detail = source.partition(":")
    base = base.replace("_alerts", "")
    label = _SOURCE_LABELS.get(base, base)
    return f"{label} ({detail})" if detail and base in _SHOW_DETAIL else label


def _age(posted_at: datetime | None) -> str:
    if not posted_at:
        return ""
    minutes = max(0, int((datetime.now(UTC) - posted_at).total_seconds() // 60))
    if minutes < 60:
        return f"{max(minutes, 1)}m ago"
    if minutes < 60 * 48:
        return f"{minutes // 60}h ago"
    return f"{minutes // 1440}d ago"


def _experience(job: Job) -> str:
    if job.min_exp is None:
        return ""
    low = f"{job.min_exp:g}"
    return f"{low}-{job.max_exp:g} yrs" if job.max_exp and job.max_exp > job.min_exp else f"{low}+ yrs"


def format_job(job: Job, *, hot: bool = False) -> str:
    esc = html.escape
    lines = [
        f"{'🔥' if hot else '💼'} <b>{esc(job.title)}</b>",
        f"🏢 {esc(job.company)}  ·  📍 {esc(job.location)}",
    ]
    facts = [part for part in (_experience(job), job.salary) if part]
    if facts:
        lines.append("🎓 " + "  ·  ".join(esc(f) for f in facts))
    age = _age(job.posted_at)
    lines.append(f"🕐 {age + '  ·  ' if age else ''}via {esc(source_label(job.source))}")
    return "\n".join(lines)


def format_digest_line(index: int, job: Job) -> str:
    where = job.location if job.location != "Unknown" else ""
    detail = " · ".join(part for part in (job.company, where, _age(job.posted_at)) if part)
    link = html.escape(job.link, quote=True)
    return f'{index}. <a href="{link}">{html.escape(job.title)}</a>\n    {html.escape(detail)}'


def chunk_digest(jobs: list[Job]) -> Iterator[tuple[list[Job], str]]:
    header = f"🔔 <b>{len(jobs)} more new job{'s' if len(jobs) != 1 else ''}</b>\n\n"
    chunk: list[Job] = []
    text = header
    for index, job in enumerate(jobs, start=1):
        line = format_digest_line(index, job) + "\n\n"
        if chunk and len(text) + len(line) > _MAX_LEN:
            yield chunk, text
            chunk, text = [], ""
        chunk.append(job)
        text += line
    if chunk:
        yield chunk, text


def format_summary(stats: dict, failing: dict[str, int]) -> str:
    """The end-of-day status message: proof the bot is alive, plus anything that needs attention."""
    lines = [f"📊 <b>Daily summary</b> · {html.escape(str(stats.get('date', '')))}"]
    sent = int(stats.get("sent", 0))
    lines.append(f"Checks today: {int(stats.get('runs', 0))}  ·  Jobs sent: {sent}")
    by_source = sorted(stats.get("by_source", {}).items(), key=lambda kv: -kv[1])
    if by_source:
        lines.append("Where they came from: " + ", ".join(f"{html.escape(name)} {count}" for name, count in by_source))
    elif not sent:
        lines.append("Nothing new matched your filters today.")
    for name, streak in sorted(failing.items()):
        lines.append(f"⚠️ {html.escape(source_label(name))} has failed {streak} check(s) in a row")
    return "\n".join(lines)


class Telegram:
    def __init__(self, token: str, chat_id: str) -> None:
        self.token = token
        self.chat_id = chat_id

    @property
    def configured(self) -> bool:
        return bool(self.token and self.chat_id)

    def _post(self, method: str, payload: dict) -> bool:
        url = _API.format(token=self.token, method=method)
        for _ in range(3):
            try:
                response = requests.post(url, json=payload, timeout=20)
            except requests.RequestException as exc:
                # Don't log the exception text: requests includes the URL, which contains the bot token.
                log.warning("Telegram request failed (%s)", type(exc).__name__)
                time.sleep(2)
                continue
            if response.status_code == 429:
                retry_after = int(response.json().get("parameters", {}).get("retry_after", 3))
                time.sleep(min(retry_after + 1, 30))
                continue
            if response.ok:
                return True
            log.error("Telegram rejected %s: %s %s", method, response.status_code, response.text[:200])
            return False
        return False

    def send_text(self, text: str, *, buttons: list[list[dict]] | None = None) -> bool:
        payload: dict = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": buttons}
        return self._post("sendMessage", payload)

    def get_updates(self, offset: int | None = None) -> list[dict] | None:
        """Fetch pending messages once. None means the API failed; [] means no pending updates."""
        if not self.configured:
            return None
        params: dict = {"timeout": 0, "limit": 100, "allowed_updates": '["message"]'}
        if offset is not None:
            params["offset"] = offset
        try:
            response = requests.get(_API.format(token=self.token, method="getUpdates"), params=params, timeout=15)
            if not response.ok:
                if response.status_code == 409:
                    log.warning("Telegram getUpdates is unavailable; remove any webhook to enable command polling")
                    return None
                log.warning("Telegram getUpdates failed (HTTP %s)", response.status_code)
                return None
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            # Never log exception text: requests includes the URL, which contains the bot token.
            log.warning("Telegram getUpdates failed (%s)", type(exc).__name__)
            return None
        valid_result = isinstance(payload, dict) and payload.get("ok") is True
        valid_result = valid_result and isinstance(payload.get("result"), list)
        if not valid_result:
            log.warning("Telegram returned an invalid getUpdates response")
            return None
        return payload["result"]

    def send_job(self, job: Job, *, hot: bool = False) -> bool:
        return self.send_text(format_job(job, hot=hot), buttons=[[{"text": "Apply / View ↗", "url": job.link}]])

    def send_digest(self, jobs: list[Job]) -> list[Job]:
        """Sends `jobs` as compact numbered lists split to fit Telegram's size limit.
        Returns the jobs that were actually delivered."""
        delivered: list[Job] = []
        for chunk, text in chunk_digest(jobs):
            if not self.send_text(text):
                break
            delivered.extend(chunk)
            time.sleep(0.3)
        return delivered
