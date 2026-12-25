"""One-shot background worker entry point, separate from the Telegram CLI pipeline."""

import logging
import sys
from dataclasses import dataclass

from .collection import collect
from .config import load_config
from .matching import MatchResult, SearchProfile, match_jobs
from .repository import MatchingCandidate, PostgresRepository
from .sources import build_sources

log = logging.getLogger(__name__)
MATCHING_BATCH_SIZE = 500
MAX_MATCHING_BATCHES_PER_PROFILE = 4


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
    matching_run_id = repository.start_matching_run(run_id, profile_count=len(profiles), job_count=0)
    try:
        match_count = 0
        processed_job_ids: set[str] = set()
        for profile in profiles:
            if not repository.ensure_profile_matching_state(profile):
                continue
            for _ in range(MAX_MATCHING_BATCHES_PER_PROFILE):
                batch: list[MatchingCandidate] = repository.next_matching_batch(
                    profile.id, config_version=profile.config_version, limit=MATCHING_BATCH_SIZE,
                )
                if not batch:
                    break
                matches: list[MatchResult] = match_jobs([candidate.job for candidate in batch], [profile])
                current = repository.persist_profile_batch(
                    profile.id,
                    config_version=profile.config_version,
                    job_ids=[candidate.job_id for candidate in batch],
                    new_job_ids=[candidate.job_id for candidate in batch if candidate.new_in_collection],
                    matches=matches,
                )
                if not current:
                    break
                match_count += len(matches)
                processed_job_ids.update(candidate.job_id for candidate in batch)
                advanced = repository.advance_matching_cursor(
                    profile.id,
                    config_version=profile.config_version,
                    job_id=batch[-1].job_id,
                    job_updated_at=batch[-1].job.last_observed_at or batch[-1].job.first_discovered_at,
                )
                if not advanced:
                    break
    except Exception as exc:
        repository.finish_matching_run(matching_run_id, status="failed", match_count=0,
                                       error_category=type(exc).__name__)
        raise
    repository.finish_matching_run(matching_run_id, status="succeeded", match_count=match_count,
                                   job_count=len(processed_job_ids))
    failed = tuple(report.source_name for report in collection.reports if report.error)
    log.info("collection run %s: jobs=%d occurrences=%d profiles=%d matches=%d failures=%d",
             run_id, len(collection.jobs), len(collection.occurrences), len(profiles), match_count, len(failed))
    return WorkerResult(run_id, matching_run_id, len(collection.jobs), len(collection.occurrences),
                        len(profiles), match_count, len(collection.reports), failed)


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
