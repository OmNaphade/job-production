import html
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum

from .util import canonical_url, fingerprint, infer_experience


class WorkMode(StrEnum):
    UNKNOWN = "unknown"
    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"


class JobStatus(StrEnum):
    ACTIVE = "active"
    POSSIBLY_STALE = "possibly_stale"
    CLOSED = "closed"
    UNKNOWN = "unknown"


@dataclass
class Job:
    title: str
    company: str
    location: str
    link: str
    source: str
    posted_at: datetime | None = None
    # Searchable text that is not shown by default: skills/tags, a description snippet, ...
    extra: str = ""
    # Minimum years of experience the posting asks for, when the source says so.
    min_exp: float | None = None
    max_exp: float | None = None
    salary: str = ""
    # Lowest advertised annual salary in lakh INR (LPA), when the source states one.
    salary_lpa: float | None = None
    score: int = 0
    external_id: str | None = None
    original_link: str | None = None
    country: str | None = None
    work_mode: WorkMode = WorkMode.UNKNOWN
    employment_type: str | None = None
    skills: list[str] = field(default_factory=list)
    salary_currency: str | None = None
    salary_period: str | None = None
    first_discovered_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    last_observed_at: datetime | None = None
    last_verified_at: datetime | None = None
    source_confidence: float | None = None
    status: JobStatus = JobStatus.UNKNOWN
    link_key: str = field(init=False)
    dedup_key: str = field(init=False)

    def __post_init__(self) -> None:
        self.work_mode = WorkMode(self.work_mode)
        self.status = JobStatus(self.status)
        self.title = " ".join(html.unescape(self.title).split())
        self.company = " ".join(html.unescape(self.company or "").split()) or "Unknown"
        self.location = _clean_location(self.location)
        title_exp = infer_experience(self.title)
        if title_exp[0] is not None:
            self.min_exp, self.max_exp = title_exp  # what the title says beats a vague structured field
        elif self.min_exp is None:
            self.min_exp, self.max_exp = infer_experience("", self.extra)
        self.original_link = self.original_link or self.link
        self.link = canonical_url(self.link)
        self.link_key = self.link
        self.dedup_key = fingerprint(self.title, self.company, self.location)
        self.skills = list(dict.fromkeys(" ".join(skill.split()) for skill in self.skills if skill.strip()))
        if self.source_confidence is not None and not 0 <= self.source_confidence <= 1:
            raise ValueError("source_confidence must be between 0 and 1")

    @property
    def source_key(self) -> str:
        """Stable source-level identity when the adapter exposes an external posting ID."""
        return f"{self.source}:{self.external_id}" if self.external_id else f"{self.source}:{self.link_key}"

    @property
    def source_id(self) -> str:
        """Stable adapter identifier, excluding a board slug or other source configuration."""
        return self.source.split(":", 1)[0]


def _clean_location(raw: str) -> str:
    """Collapses whitespace and drops repeated parts ("Telangana, Telangana, India")."""
    parts: list[str] = []
    for part in html.unescape(raw or "").split(","):
        part = " ".join(part.split())
        if part and part.lower() not in (p.lower() for p in parts):
            parts.append(part)
    return ", ".join(parts) or "Unknown"
