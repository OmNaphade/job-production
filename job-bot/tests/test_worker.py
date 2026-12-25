from datetime import UTC, datetime

from jobalert import worker
from jobalert.matching import SearchProfile
from jobalert.models import Job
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
        self.matches = None
        self.matching_finished = None

    def persist_collection(self, collection):
        self.collection = collection
        return "run-1"

    def load_active_profiles(self):
        return self.profiles

    def persist_matches(self, matches):
        self.matches = list(matches)
        return len(matches)

    def start_matching_run(self, collection_run_id, *, profile_count, job_count):
        assert collection_run_id == "run-1"
        assert profile_count >= 0 and job_count >= 0
        return "matching-1"

    def finish_matching_run(self, run_id, *, status, match_count, error_category=None):
        self.matching_finished = (run_id, status, match_count, error_category)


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
    assert repository.matching_finished == ("matching-1", "succeeded", 1, None)


def test_worker_isolates_source_failures_and_returns_successful_results(monkeypatch):
    source = FixedSource("remoteok", error="rate limited")
    monkeypatch.setattr(worker, "build_sources", lambda config, production: [source])
    repository = Repository()

    result = worker.run_once({"sources": {}}, repository)

    assert result.sources == 1 and result.failed_sources == ("remoteok",)
    assert result.jobs == 0 and repository.matches == []
    assert repository.matching_finished == ("matching-1", "succeeded", 0, None)


def test_worker_records_matching_failure_before_reraising(monkeypatch):
    monkeypatch.setattr(worker, "build_sources", lambda config, production: [])
    monkeypatch.setattr(worker, "match_jobs", lambda jobs, profiles: (_ for _ in ()).throw(RuntimeError("failed")))
    repository = Repository()

    try:
        worker.run_once({"sources": {}}, repository)
        raised = False
    except RuntimeError:
        raised = True

    assert raised
    assert repository.matching_finished == ("matching-1", "failed", 0, "RuntimeError")
