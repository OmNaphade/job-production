from datetime import UTC, datetime

from jobalert import worker
from jobalert.matching import SearchProfile
from jobalert.models import Job
from jobalert.repository import MatchingCandidate
from jobalert.sources.base import Source


class FixedSource(Source):
    def __init__(self, name, jobs=(), error=None):
        self.name, self.jobs, self.error = name, list(jobs), error

    def fetch(self):
        if self.error:
            raise RuntimeError(self.error)
        return self.jobs


class Repository:
    def __init__(self, profiles=()):
        self.profiles = list(profiles)
        self.collection = None
        self.matches = []
        self.matching_finished = None
        self.cursor_advanced = []
        self.replaced_batches = []

    def persist_collection(self, collection):
        self.collection = collection
        return "run-1"

    def load_active_profiles(self):
        return self.profiles

    def persist_matches(self, matches):
        self.matches = (self.matches or []) + list(matches)
        return len(matches)

    def persist_profile_batch(self, profile_id, *, config_version, job_ids, new_job_ids, matches):
        self.replaced_batches.append((profile_id, config_version, list(job_ids), list(new_job_ids)))
        return self.persist_matches(matches) >= 0

    def ensure_profile_matching_state(self, profile):
        return True

    def next_matching_batch(self, profile_id, *, config_version, limit):
        if self.cursor_advanced:
            return []
        jobs = self.collection.jobs if self.collection else []
        return [MatchingCandidate(str(index + 1), job, True) for index, job in enumerate(jobs)]

    def advance_matching_cursor(self, profile_id, *, config_version, job_id, job_updated_at):
        self.cursor_advanced.append((profile_id, config_version, job_id))
        return True

    def start_matching_run(self, collection_run_id, *, profile_count, job_count):
        assert collection_run_id == "run-1"
        assert profile_count >= 0 and job_count >= 0
        return "matching-1"

    def finish_matching_run(self, run_id, *, status, match_count, job_count=None, error_category=None):
        self.matching_finished = (run_id, status, match_count, job_count, error_category)


def test_worker_persists_collection_before_profile_matches(monkeypatch):
    posted = datetime(2026, 12, 25, tzinfo=UTC)
    job = Job("Python Engineer", "Acme", "Pune", "https://jobs.test/1", "remoteok", posted_at=posted,
              extra="Python FastAPI")
    profile = SearchProfile("profile-1", "user-1", "Python", target_titles=("Python Engineer",),
                            required_skills=("Python",))
    source = FixedSource("remoteok", [job])
    monkeypatch.setattr(worker, "build_sources", lambda config, production: [source])
    repository = Repository([profile])

    result = worker.run_once({"sources": {}}, repository)

    assert result.collection_run_id == "run-1"
    assert result.matching_run_id == "matching-1"
    assert (result.jobs, result.occurrences, result.profiles, result.matches, result.sources) == (1, 1, 1, 1, 1)
    assert repository.collection is not None and len(repository.matches) == 1
    assert repository.matching_finished == ("matching-1", "succeeded", 1, 1, None)
    assert repository.cursor_advanced == [("profile-1", 1, "1")]
    assert repository.replaced_batches == [("profile-1", 1, ["1"], ["1"])]


def test_worker_isolates_source_failures_and_returns_successful_results(monkeypatch):
    source = FixedSource("remoteok", error="rate limited")
    monkeypatch.setattr(worker, "build_sources", lambda config, production: [source])
    repository = Repository()

    result = worker.run_once({"sources": {}}, repository)

    assert result.sources == 1 and result.failed_sources == ("remoteok",)
    assert result.jobs == 0 and repository.matches == []
    assert repository.matching_finished == ("matching-1", "succeeded", 0, 0, None)


def test_worker_refreshes_profile_backlog_without_new_collection_jobs(monkeypatch):
    historical = Job("Python Engineer", "Acme", "Pune", "https://jobs.test/history", "catalog")
    profile = SearchProfile("profile-1", "user-1", "Python", target_titles=("Python Engineer",),
                            config_version=3)
    monkeypatch.setattr(worker, "build_sources", lambda config, production: [])
    repository = Repository([profile])
    pending = [MatchingCandidate("job-history", historical, False)]
    repository.next_matching_batch = lambda profile_id, *, config_version, limit: pending if not repository.cursor_advanced else []

    result = worker.run_once({"sources": {}}, repository)

    assert result.jobs == 0 and result.matches == 1
    assert repository.cursor_advanced == [("profile-1", 3, "job-history")]
    assert repository.matching_finished == ("matching-1", "succeeded", 1, 1, None)


def test_worker_records_matching_failure_before_reraising(monkeypatch):
    job = Job("Python Engineer", "Acme", "Pune", "https://jobs.test/2", "remoteok")
    profile = SearchProfile("profile-1", "user-1", "Python", target_titles=("Python Engineer",))
    monkeypatch.setattr(worker, "build_sources", lambda config, production: [FixedSource("remoteok")])
    monkeypatch.setattr(worker, "match_jobs", lambda jobs, profiles: (_ for _ in ()).throw(RuntimeError("failed")))
    repository = Repository([profile])
    repository.next_matching_batch = lambda profile_id, *, config_version, limit: (
        [MatchingCandidate("job-2", job, False)] if not repository.cursor_advanced else []
    )

    try:
        worker.run_once({"sources": {}}, repository)
        raised = False
    except RuntimeError:
        raised = True

    assert raised
    assert repository.matching_finished == ("matching-1", "failed", 0, None, "RuntimeError")
