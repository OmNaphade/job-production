"""Source-independent collection orchestration for the shared job catalog."""

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .models import Job
from .sources.base import Source

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SourceFetch:
    source_id: str
    source_name: str
    fetched: int = 0
    error: str | None = None


@dataclass
class CollectionResult:
    """Jobs are globally unique by canonical URL; `occurrences` retains source provenance."""

    jobs: list[Job] = field(default_factory=list)
    occurrences: list[Job] = field(default_factory=list)
    reports: list[SourceFetch] = field(default_factory=list)


def collect(sources: list[Source], *, workers: int = 8) -> CollectionResult:
    """Fetch all adapters independently; empty success and failed request remain distinguishable."""
    if workers < 1:
        raise ValueError("workers must be at least one")

    def fetch(source: Source) -> tuple[Source, list[Job], SourceFetch]:
        try:
            records = source.fetch()
            return source, records, SourceFetch(source.source_id, source.name, fetched=len(records))
        except Exception as exc:  # isolate adapter failures from every other source
            log.exception("source collection failed: %s", source.name)
            return source, [], SourceFetch(source.source_id, source.name, error=str(exc)[:300])

    with ThreadPoolExecutor(max_workers=min(workers, max(1, len(sources)))) as executor:
        fetched = list(executor.map(fetch, sources))

    result = CollectionResult()
    by_url: dict[str, Job] = {}
    by_source_identity: set[str] = set()
    for _source, records, report in fetched:
        result.reports.append(report)
        for job in records:
            if job.source_key in by_source_identity:
                continue
            by_source_identity.add(job.source_key)
            result.occurrences.append(job)
            current = by_url.get(job.link_key)
            if current is None:
                by_url[job.link_key] = job
                result.jobs.append(job)
            else:
                # The shared canonical record keeps missing values unknown and takes only stronger
                # factual fields from another occurrence. Source provenance remains in occurrences.
                _merge_known(current, job)
    return result


def _merge_known(target: Job, occurrence: Job) -> None:
    for field_name in ("posted_at", "country", "employment_type", "salary_currency", "salary_period"):
        if getattr(target, field_name) is None and getattr(occurrence, field_name) is not None:
            setattr(target, field_name, getattr(occurrence, field_name))
    if target.work_mode.value == "unknown" and occurrence.work_mode.value != "unknown":
        target.work_mode = occurrence.work_mode
    if not target.salary and occurrence.salary:
        target.salary = occurrence.salary
    if target.salary_lpa is None and occurrence.salary_lpa is not None:
        target.salary_lpa = occurrence.salary_lpa
    if not target.extra and occurrence.extra:
        target.extra = occurrence.extra
    target.skills = list(dict.fromkeys(target.skills + occurrence.skills))
    if occurrence.source_confidence is not None:
        target.source_confidence = max(target.source_confidence or 0, occurrence.source_confidence)
