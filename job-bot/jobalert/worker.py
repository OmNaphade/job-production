"""One-shot background worker entry point, separate from the Telegram CLI pipeline."""

import logging
import sys
from dataclasses import dataclass

from .collection import collect
from .config import load_config
from .matching import MatchResult, SearchProfile, match_jobs
from .repository import PostgresRepository
from .sources import build_sources

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class WorkerResult:
    collection_run_id: str
    matching_run_id: str
    jobs: int
    occurrences: int
    profiles: int
    matches: int
    sources: int
    failed_sources: tuple[str, ...]


def run_once(config: dict, repository: PostgresRepository, *, production: bool = True,
             workers: int = 8) -> WorkerResult:
    """Collect the shared catalog, persist it, then persist independent profile matches."""
    sources = build_sources(config, production=production)
    collection = collect(sources, workers=workers)
    run_id = repository.persist_collection(collection)
    profiles: list[SearchProfile] = repository.load_active_profiles()
    matching_run_id = repository.start_matching_run(run_id, profile_count=len(profiles),
                                                      job_count=len(collection.jobs))
    try:
        matches: list[MatchResult] = match_jobs(collection.jobs, profiles)
        repository.persist_matches(matches)
    except Exception as exc:
        repository.finish_matching_run(matching_run_id, status="failed", match_count=0,
                                       error_category=type(exc).__name__)
        raise
    repository.finish_matching_run(matching_run_id, status="succeeded", match_count=len(matches))
    failed = tuple(report.source_name for report in collection.reports if report.error)
    log.info("collection run %s: jobs=%d occurrences=%d profiles=%d matches=%d failures=%d",
             run_id, len(collection.jobs), len(collection.occurrences), len(profiles), len(matches), len(failed))
    return WorkerResult(run_id, matching_run_id, len(collection.jobs), len(collection.occurrences),
                        len(profiles), len(matches), len(collection.reports), failed)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    repository = PostgresRepository.from_env()
    try:
        config = load_config()
        result = run_once(config, repository, production=True,
                          workers=int(config.get("run", {}).get("collection_workers", 8)))
        return 1 if result.sources > 0 and len(result.failed_sources) == result.sources else 0
    finally:
        repository.close()


if __name__ == "__main__":
    sys.exit(main())
