from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import create_engine

from jobalert.collection import CollectionResult
from jobalert.matching import MatchResult, SearchProfile
from jobalert.models import Job, WorkMode
from jobalert.query_planner import PlannedQuery
from jobalert.repository import PostgresRepository, RepositoryConfigurationError, _job_values, _profile_from_row

NOW = datetime(2026, 12, 25, tzinfo=UTC)


class Result:
    def __init__(self, *, scalar=None, rows=(), rowcount=1):
        self.value, self.rows, self.rowcount = scalar, list(rows), rowcount

    def scalar_one(self):
        return self.value

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None

    def one(self):
        if len(self.rows) != 1:
            raise AssertionError("expected one result row")
        return self.rows[0]

    def __iter__(self):
        return iter(self.rows)


class Connection:
    def __init__(self):
        self.calls = []

    def execute(self, statement, parameters=None):
        sql = str(statement)
        parameters = parameters or {}
        self.calls.append((sql, parameters))
        if "INSERT INTO public.collection_runs" in sql:
            return Result(scalar=uuid4())
        if "INSERT INTO public.matching_runs" in sql:
            return Result(scalar=uuid4())
        if "FROM public.notification_batches b" in sql:
            return Result(rows=[])
        if "FROM public.notification_preferences p" in sql:
            return Result(rows=[{"user_id": str(uuid4()), "max_jobs_per_digest": 5,
                                 "email": "candidate@example.test"}])
        if "SELECT id FROM public.notification_outbox" in sql:
            return Result(rows=[(uuid4(),)])
        if "INSERT INTO public.notification_batches" in sql:
            return Result(rows=[{"id": uuid4(), "user_id": parameters["user_id"],
                                 "idempotency_key": parameters["idempotency_key"], "attempt_count": 1}])
        if "SELECT id, payload FROM public.notification_outbox" in sql:
            return Result(rows=[{"id": uuid4(), "payload": {"title": "Python Engineer"}}])
        if "INSERT INTO public.jobs" in sql:
            return Result(scalar=f"job-{len(self.calls)}")
        if "SELECT id, canonical_url" in sql:
            return Result(rows=[{"id": f"job-{index}", "canonical_url": url}
                                for index, url in enumerate(parameters["urls"])])
        if "SELECT 1 FROM public.search_profiles p" in sql:
            return Result(rows=[{"?column?": 1}])
        if "SELECT id FROM public.search_profiles" in sql:
            return Result(rows=[{"id": parameters["profile_id"]}])
        if "SELECT j.id, j.created_at >= p.updated_at" in sql:
            return Result(rows=[{"id": uuid4(), "new_in_collection": True,
                                 "canonical_url": "https://jobs.example/python",
                                 "title": "Python Engineer", "company": "Acme", "location": "Pune",
                                 "country": "India", "description": "FastAPI", "work_mode": "remote",
                                 "employment_type": None, "min_experience": None, "max_experience": None,
                                 "skills": ["Python"], "salary_text": None, "salary_min": None,
                                 "salary_currency": None, "salary_period": None, "posted_at": NOW,
                                 "first_discovered_at": NOW, "last_observed_at": NOW,
                                 "last_verified_at": None, "source_confidence": None, "status": "active"}])
        return Result()


class Engine:
    dialect = SimpleNamespace(name="postgresql")

    def __init__(self):
        self.connection = Connection()
        self.disposed = False

    @contextmanager
    def begin(self):
        yield self.connection

    @contextmanager
    def connect(self):
        yield self.connection

    def dispose(self):
        self.disposed = True


def sample_job(**overrides):
    values = {"title": "Python Engineer", "company": "Acme", "location": "Pune, India",
              "link": "https://jobs.example/python", "source": "greenhouse:acme", "external_id": "req-1",
              "extra": "FastAPI", "skills": ["Python", "FastAPI"], "work_mode": WorkMode.REMOTE}
    values.update(overrides)
    return Job(**values)


def test_repository_requires_postgresql_and_url_is_server_only(monkeypatch):
    with pytest.raises(RepositoryConfigurationError, match="requires PostgreSQL"):
        PostgresRepository(create_engine("sqlite://"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RepositoryConfigurationError, match="DATABASE_URL"):
        PostgresRepository.from_env()


def test_profile_row_conversion_preserves_ownership_and_unknown_values():
    row = {"id": uuid4(), "user_id": uuid4(), "name": "Backend", "target_titles": ["Python Engineer"],
           "required_skills": ["Python"], "preferred_skills": [], "excluded_keywords": [], "locations": ["Pune"],
           "work_modes": ["remote"], "employment_types": [], "preferred_companies": [], "excluded_companies": [],
           "min_experience": Decimal("1.0"), "max_experience": Decimal("4.0"), "min_salary": None,
           "max_salary": None, "salary_currency": None, "max_age_days": 30, "min_score": 60,
           "active": True, "config_version": 3}
    profile = _profile_from_row(row)
    assert profile.user_id == str(row["user_id"])
    assert profile.work_modes == (WorkMode.REMOTE,) and profile.min_experience == 1.0
    assert profile.min_salary is None and profile.config_version == 3


def test_job_persistence_values_keep_unknown_salary_and_source_identity():
    job = sample_job(salary_lpa=None, salary="", min_exp=None, work_mode="unknown",
                     last_observed_at=NOW.replace(day=24))
    values = _job_values(job, NOW)
    assert values["salary_min"] is None and values["salary_currency"] is None
    assert values["last_observed_at"] == NOW
    assert values["status"] == "unknown" and values["work_mode"] == "unknown"
    assert job.source_id == "greenhouse" and job.source_key == "greenhouse:acme:req-1"


def test_collection_persistence_writes_shared_job_and_all_source_occurrences():
    engine = Engine()
    repository = PostgresRepository(engine)
    first = sample_job()
    second = sample_job(source="lever:acme", external_id="req-2", link=first.link, extra="PostgreSQL")
    collection = CollectionResult(
        jobs=[first], occurrences=[first, second],
    )
    run_id = repository.persist_collection(collection)
    statements = [sql for sql, _ in engine.connection.calls]
    assert run_id and sum("INSERT INTO public.jobs" in sql for sql in statements) == 1
    assert sum("INSERT INTO public.job_occurrences" in sql for sql in statements) == 2
    assert "partial" in engine.connection.calls[0][1]["status"] or engine.connection.calls[0][1]["status"] == "succeeded"
    assert engine.connection.calls[-1][1]["source_id"] == "lever"


def test_match_persistence_is_idempotent_and_suppresses_refresh_notifications():
    engine = Engine()
    repository = PostgresRepository(engine)
    url = "https://jobs.example/python"
    match = MatchResult("profile-id", "user-id", url, 86, ("Python matches.",), matched_at=NOW)
    assert repository.persist_matches([match]) == 1
    sql, params = engine.connection.calls[-1]
    assert "ON CONFLICT (profile_id, job_id)" in sql
    assert "notification_eligible = false" in sql and params["score"] == 86


def test_source_query_state_is_persisted_and_due_limits_are_bounded():
    engine = Engine()
    repository = PostgresRepository(engine)
    plan = PlannedQuery("remoteok", (("title", "python"),), ("profile-1",), 1)
    assert repository.schedule_source_queries([plan], next_eligible_at=NOW) == 1
    sql, params = engine.connection.calls[-1]
    assert "ON CONFLICT (id)" in sql and params["id"] == plan.id
    with pytest.raises(ValueError, match="limit"):
        repository.due_source_queries(limit=0)
    repository.record_source_query_result(plan.id, success=False, next_eligible_at=NOW)
    assert "disabled_until" in engine.connection.calls[-1][0]


def test_matching_run_is_durable_and_only_finishes_once():
    engine = Engine()
    repository = PostgresRepository(engine)
    run_id = repository.start_matching_run(str(uuid4()), profile_count=2, job_count=10)
    repository.finish_matching_run(run_id, status="succeeded", match_count=4)
    sql, params = engine.connection.calls[-1]
    assert "status = 'running'" in sql
    assert params["status"] == "succeeded" and params["match_count"] == 4
    with pytest.raises(ValueError, match="succeeded or failed"):
        repository.finish_matching_run(run_id, status="running", match_count=0)


def test_profile_matching_cursor_resets_by_version_and_advances_monotonically():
    engine = Engine()
    repository = PostgresRepository(engine)
    profile = SearchProfile(str(uuid4()), str(uuid4()), "Backend", config_version=4)
    assert repository.ensure_profile_matching_state(profile)
    batch = repository.next_matching_batch(profile.id, config_version=profile.config_version)
    assert len(batch) == 1 and batch[0].job.title == "Python Engineer" and batch[0].new_in_collection
    assert repository.advance_matching_cursor(profile.id, config_version=4,
                                              job_id=str(batch[0].job_id), job_updated_at=NOW)
    sql = [statement for statement, _ in engine.connection.calls]
    assert any("profile_matching_state" in statement and "ON CONFLICT" in statement for statement in sql)
    assert any("last_observed_at, j.id" in statement for statement in sql)
    with pytest.raises(ValueError, match="limit"):
        repository.next_matching_batch(profile.id, config_version=4, limit=2_001)


def test_profile_batch_atomically_removes_stale_matches_and_writes_current_results():
    engine = Engine()
    repository = PostgresRepository(engine)
    profile_id = str(uuid4())
    job_id = str(uuid4())
    assert repository.persist_profile_batch(profile_id, config_version=2, job_ids=[job_id], new_job_ids=[], matches=[])
    statements = [sql for sql, _ in engine.connection.calls]
    assert any("FOR SHARE" in sql for sql in statements)
    assert any("DELETE FROM public.job_matches" in sql and "uuid[]" in sql for sql in statements)


def test_newly_discovered_eligible_profile_match_is_enqueued_once():
    engine = Engine()
    repository = PostgresRepository(engine)
    profile_id, user_id, job_id = str(uuid4()), str(uuid4()), str(uuid4())
    match = MatchResult(profile_id, user_id, "https://jobs.example/python", 91,
                        ("Python matches.",), profile_config_version=2, matched_at=NOW)
    assert repository.persist_profile_batch(profile_id, config_version=2, job_ids=[job_id],
                                            new_job_ids=[job_id], matches=[match])
    statements = [sql for sql, _ in engine.connection.calls]
    assert any("INSERT INTO public.notification_outbox" in sql and "prefs.frequency" in sql for sql in statements)
    assert any("SET notification_eligible = true" in sql for sql in statements)


def test_notification_digest_claim_is_locked_and_records_delivery_rows():
    engine = Engine()
    repository = PostgresRepository(engine)
    digest = repository.claim_notification_digest()
    assert digest is not None and digest.recipient == "candidate@example.test"
    assert digest.attempt_count == 1 and digest.items[0].payload["title"] == "Python Engineer"
    assert repository.finish_notification_digest(digest.batch_id, attempt_count=1, accepted=True,
                                                provider="resend", provider_message_id="re_123")
    statements = [sql for sql, _ in engine.connection.calls]
    assert any("FOR UPDATE OF p SKIP LOCKED" in sql for sql in statements)
    assert any("FOR UPDATE SKIP LOCKED" in sql for sql in statements)
    assert any("INSERT INTO public.notification_deliveries" in sql for sql in statements)
