"""PostgreSQL persistence for the shared catalog and worker-owned records."""

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import Engine, create_engine, text

from .collection import CollectionResult
from .config import env
from .matching import MatchResult, SearchProfile
from .models import Job, JobStatus, WorkMode
from .query_planner import PlannedQuery

log = logging.getLogger(__name__)


class RepositoryConfigurationError(RuntimeError):
    """Database configuration is missing or does not target PostgreSQL."""


@dataclass(frozen=True)
class MatchingCandidate:
    """A catalog job and its database key for safe matching-cursor advancement."""

    job_id: str
    job: Job
    new_in_collection: bool


@dataclass(frozen=True)
class NotificationDigestItem:
    outbox_id: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class ClaimedNotificationDigest:
    batch_id: str
    idempotency_key: str
    attempt_count: int
    recipient: str | None
    items: tuple[NotificationDigestItem, ...]


class PostgresRepository:
    """Small transaction-scoped repository; schema and RLS live in the SQL migrations."""

    def __init__(self, engine: Engine) -> None:
        if engine.dialect.name != "postgresql":
            raise RepositoryConfigurationError("the worker repository requires PostgreSQL")
        self.engine = engine

    @classmethod
    def from_env(cls, *, pool_size: int = 5, max_overflow: int = 2) -> "PostgresRepository":
        url = env("DATABASE_URL")
        if not url:
            raise RepositoryConfigurationError("DATABASE_URL is required by the worker")
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url.removeprefix("postgres://")
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
        if not url.startswith("postgresql+psycopg://"):
            raise RepositoryConfigurationError("DATABASE_URL must use PostgreSQL with psycopg")
        engine = create_engine(url, pool_pre_ping=True, pool_size=pool_size, max_overflow=max_overflow)
        return cls(engine)

    def close(self) -> None:
        self.engine.dispose()

    def load_active_profiles(self) -> list[SearchProfile]:
        statement = text("""
            SELECT id, user_id, name, target_titles, required_skills, preferred_skills,
                   excluded_keywords, locations, work_modes, employment_types, preferred_companies,
                   excluded_companies, min_experience, max_experience, min_salary, max_salary,
                   salary_currency, max_age_days, min_score, active, config_version
            FROM public.search_profiles
            WHERE active = true
            ORDER BY user_id, id
        """)
        with self.engine.connect() as connection:
            rows = connection.execute(statement).mappings().all()
        return [_profile_from_row(row) for row in rows]

    def ensure_profile_matching_state(self, profile: SearchProfile) -> bool:
        """Initialize or reset the profile cursor, unless its version changed during the read."""
        statement = text("""
            INSERT INTO public.profile_matching_state (profile_id, config_version)
            SELECT id, config_version FROM public.search_profiles
            WHERE id = CAST(:profile_id AS uuid) AND active = true AND config_version = :config_version
            ON CONFLICT (profile_id) DO UPDATE SET
                config_version = EXCLUDED.config_version,
                cursor_at = NULL,
                cursor_job_id = NULL,
                updated_at = now()
            WHERE profile_matching_state.config_version <> EXCLUDED.config_version
        """)
        current = text("""
            SELECT 1 FROM public.search_profiles p
            JOIN public.profile_matching_state s ON s.profile_id = p.id
            WHERE p.id = CAST(:profile_id AS uuid) AND p.active = true
              AND p.config_version = :config_version AND s.config_version = :config_version
        """)
        with self.engine.begin() as connection:
            connection.execute(statement, {"profile_id": profile.id, "config_version": profile.config_version})
            return connection.execute(current, {"profile_id": profile.id,
                                                "config_version": profile.config_version}).first() is not None

    def next_matching_batch(self, profile_id: str, *, config_version: int,
                            limit: int = 500) -> list[MatchingCandidate]:
        """Load the next bounded page after a profile's durable catalog cursor."""
        if limit < 1 or limit > 2_000:
            raise ValueError("limit must be between 1 and 2000")
        statement = text("""
            SELECT j.id, j.created_at >= p.updated_at AS new_in_collection,
                   j.canonical_url, j.title, j.company, j.location, j.country, j.description,
                   j.work_mode, j.employment_type, j.min_experience, j.max_experience, j.skills,
                   j.salary_text, j.salary_min, j.salary_currency, j.salary_period, j.posted_at,
                   j.first_discovered_at, j.last_observed_at, j.last_verified_at,
                   j.source_confidence, j.status
            FROM public.profile_matching_state s
            JOIN public.search_profiles p ON p.id = s.profile_id
            JOIN public.jobs j ON (s.cursor_at IS NULL OR (j.last_observed_at, j.id) > (s.cursor_at, s.cursor_job_id))
            WHERE s.profile_id = CAST(:profile_id AS uuid) AND s.config_version = :config_version
              AND p.active = true AND p.config_version = :config_version
              AND (j.posted_at IS NULL OR j.posted_at >= now() - interval '365 days')
            ORDER BY j.last_observed_at, j.id
            LIMIT :limit
        """)
        with self.engine.connect() as connection:
            rows = connection.execute(statement, {"profile_id": profile_id, "config_version": config_version,
                                                  "limit": limit}).mappings().all()
        return [MatchingCandidate(str(row["id"]), _job_from_row(row), row["new_in_collection"]) for row in rows]

    def advance_matching_cursor(self, profile_id: str, *, config_version: int,
                                job_id: str, job_updated_at: datetime) -> bool:
        """Advance only after writes succeed and only while the profile version is unchanged."""
        statement = text("""
            UPDATE public.profile_matching_state s SET cursor_at = :cursor_at,
                cursor_job_id = CAST(:job_id AS uuid), updated_at = now()
            WHERE s.profile_id = CAST(:profile_id AS uuid) AND s.config_version = :config_version
              AND EXISTS (SELECT 1 FROM public.search_profiles p
                          WHERE p.id = s.profile_id AND p.active = true
                            AND p.config_version = :config_version)
              AND (s.cursor_at IS NULL OR (s.cursor_at, s.cursor_job_id) <
                   (:cursor_at, CAST(:job_id AS uuid)))
        """)
        with self.engine.begin() as connection:
            result = connection.execute(statement, {"profile_id": profile_id, "config_version": config_version,
                                                    "job_id": job_id, "cursor_at": job_updated_at})
        return result.rowcount == 1

    def persist_collection(self, collection: CollectionResult) -> str:
        """Upsert normalized jobs and source occurrences in one transaction and record run metrics."""
        now = datetime.now(UTC)
        report_errors = [report for report in collection.reports if report.error]
        successes = len(collection.reports) - len(report_errors)
        status = "partial" if report_errors and successes else "failed" if report_errors else "succeeded"
        metrics = {
            "jobs": len(collection.jobs),
            "occurrences": len(collection.occurrences),
            "sources": [
                {"source_id": report.source_id, "source_name": report.source_name,
                 "fetched": report.fetched, "error": report.error}
                for report in collection.reports
            ],
        }
        run_statement = text("""
            INSERT INTO public.collection_runs (task_type, status, started_at, finished_at, metrics)
            VALUES ('collection', :status, :now, :now, CAST(:metrics AS jsonb))
            RETURNING id
        """)
        job_statement = text("""
            INSERT INTO public.jobs (
                canonical_url, title, company, location, country, description, work_mode,
                employment_type, min_experience, max_experience, skills, salary_text,
                salary_min, salary_max, salary_currency, salary_period, posted_at,
                first_discovered_at, last_observed_at, last_verified_at, source_confidence, status
            ) VALUES (
                :canonical_url, :title, :company, :location, :country, :description, :work_mode,
                :employment_type, :min_experience, :max_experience, :skills, :salary_text,
                :salary_min, :salary_max, :salary_currency, :salary_period, :posted_at,
                :first_discovered_at, :last_observed_at, :last_verified_at, :source_confidence, :status
            )
            ON CONFLICT (canonical_url) DO UPDATE SET
                title = EXCLUDED.title,
                company = CASE WHEN EXCLUDED.company <> 'Unknown' THEN EXCLUDED.company ELSE jobs.company END,
                location = CASE WHEN EXCLUDED.location <> 'Unknown' THEN EXCLUDED.location ELSE jobs.location END,
                country = COALESCE(EXCLUDED.country, jobs.country),
                description = COALESCE(NULLIF(EXCLUDED.description, ''), jobs.description),
                work_mode = CASE WHEN EXCLUDED.work_mode <> 'unknown' THEN EXCLUDED.work_mode ELSE jobs.work_mode END,
                employment_type = COALESCE(EXCLUDED.employment_type, jobs.employment_type),
                min_experience = COALESCE(EXCLUDED.min_experience, jobs.min_experience),
                max_experience = COALESCE(EXCLUDED.max_experience, jobs.max_experience),
                skills = ARRAY(
                    SELECT DISTINCT value
                    FROM unnest(COALESCE(jobs.skills, ARRAY[]::text[]) ||
                                COALESCE(EXCLUDED.skills, ARRAY[]::text[])) AS skill(value)
                ),
                salary_text = COALESCE(NULLIF(EXCLUDED.salary_text, ''), jobs.salary_text),
                salary_min = COALESCE(EXCLUDED.salary_min, jobs.salary_min),
                salary_max = COALESCE(EXCLUDED.salary_max, jobs.salary_max),
                salary_currency = COALESCE(EXCLUDED.salary_currency, jobs.salary_currency),
                salary_period = COALESCE(EXCLUDED.salary_period, jobs.salary_period),
                posted_at = COALESCE(jobs.posted_at, EXCLUDED.posted_at),
                last_observed_at = GREATEST(jobs.last_observed_at, EXCLUDED.last_observed_at),
                last_verified_at = COALESCE(EXCLUDED.last_verified_at, jobs.last_verified_at),
                source_confidence = CASE
                    WHEN jobs.source_confidence IS NULL THEN EXCLUDED.source_confidence
                    WHEN EXCLUDED.source_confidence IS NULL THEN jobs.source_confidence
                    ELSE GREATEST(jobs.source_confidence, EXCLUDED.source_confidence)
                END,
                status = CASE WHEN EXCLUDED.status IN ('active', 'closed')
                              THEN EXCLUDED.status ELSE jobs.status END,
                updated_at = now()
            RETURNING id
        """)
        occurrence_statement = text("""
            INSERT INTO public.job_occurrences (
                job_id, source_id, source_key, external_id, original_url, source_posted_at,
                first_seen_at, last_seen_at
            ) VALUES (
                :job_id, :source_id, :source_key, :external_id, :original_url, :source_posted_at,
                :now, :now
            )
            ON CONFLICT (source_key) DO UPDATE SET
                job_id = EXCLUDED.job_id,
                external_id = COALESCE(EXCLUDED.external_id, job_occurrences.external_id),
                original_url = EXCLUDED.original_url,
                source_posted_at = COALESCE(EXCLUDED.source_posted_at, job_occurrences.source_posted_at),
                last_seen_at = GREATEST(job_occurrences.last_seen_at, EXCLUDED.last_seen_at)
        """)

        with self.engine.begin() as connection:
            run_id = connection.execute(run_statement, {
                "status": status, "now": now, "metrics": json.dumps(metrics, separators=(",", ":")),
            }).scalar_one()
            job_ids: dict[str, Any] = {}
            for job in collection.jobs:
                job_id = connection.execute(job_statement, _job_values(job, now)).scalar_one()
                job_ids[job.link_key] = job_id
            for occurrence in collection.occurrences:
                job_id = job_ids.get(occurrence.link_key)
                if job_id is None:
                    # CollectionResult is expected to retain every occurrence's canonical job.
                    raise ValueError(f"collection occurrence has no canonical job: {occurrence.source_key}")
                connection.execute(occurrence_statement, {
                    "job_id": job_id,
                    "source_id": occurrence.source_id,
                    "source_key": occurrence.source_key,
                    "external_id": occurrence.external_id,
                    "original_url": occurrence.original_link or occurrence.link,
                    "source_posted_at": occurrence.posted_at,
                    "now": now,
                })
        return str(run_id)

    def persist_matches(self, matches: list[MatchResult]) -> int:
        """Persist results idempotently; preference refreshes never enqueue notifications here."""
        with self.engine.begin() as connection:
            return self._persist_matches(connection, matches)

    def persist_profile_batch(self, profile_id: str, *, config_version: int, job_ids: list[str],
                              new_job_ids: list[str],
                              matches: list[MatchResult]) -> bool:
        """Replace this profile's results for a batch while its configuration is locked and current."""
        if any(match.profile_id != profile_id or match.profile_config_version != config_version for match in matches):
            raise ValueError("profile batch matches must use the current profile id and configuration version")
        if not job_ids:
            return True
        lock_profile = text("""
            SELECT id FROM public.search_profiles
            WHERE id = CAST(:profile_id AS uuid) AND active = true AND config_version = :config_version
            FOR SHARE
        """)
        delete = text("""
            DELETE FROM public.job_matches
            WHERE profile_id = CAST(:profile_id AS uuid) AND job_id = ANY(CAST(:job_ids AS uuid[]))
        """)
        enqueue = text("""
            INSERT INTO public.notification_outbox (user_id, profile_id, idempotency_key, payload, next_attempt_at)
            SELECT m.user_id, m.profile_id, 'match:' || m.profile_id::text || ':' || m.job_id::text,
                   jsonb_build_object('job_id', j.id, 'title', j.title, 'company', j.company,
                       'location', j.location, 'url', j.canonical_url, 'score', m.score,
                       'reasons', m.reasons, 'profile_name', p.name),
                   CASE prefs.frequency
                     WHEN 'instant' THEN now()
                     WHEN 'daily' THEN CASE
                       WHEN (((now() AT TIME ZONE prefs.timezone)::date + prefs.delivery_time)
                              AT TIME ZONE prefs.timezone) > now()
                       THEN (((now() AT TIME ZONE prefs.timezone)::date + prefs.delivery_time)
                              AT TIME ZONE prefs.timezone)
                       ELSE ((((now() AT TIME ZONE prefs.timezone)::date + 1) + prefs.delivery_time)
                              AT TIME ZONE prefs.timezone)
                     END
                     ELSE CASE
                       WHEN ((date_trunc('week', now() AT TIME ZONE prefs.timezone)::date + prefs.delivery_time)
                              AT TIME ZONE prefs.timezone) > now()
                       THEN ((date_trunc('week', now() AT TIME ZONE prefs.timezone)::date + prefs.delivery_time)
                              AT TIME ZONE prefs.timezone)
                       ELSE (((date_trunc('week', now() AT TIME ZONE prefs.timezone)::date + 7) + prefs.delivery_time)
                              AT TIME ZONE prefs.timezone)
                     END
                   END
            FROM public.job_matches m
            JOIN public.jobs j ON j.id = m.job_id
            JOIN public.search_profiles p ON p.id = m.profile_id
            JOIN public.notification_preferences prefs ON prefs.user_id = m.user_id
            WHERE m.profile_id = CAST(:profile_id AS uuid) AND m.job_id = ANY(CAST(:new_job_ids AS uuid[]))
              AND prefs.enabled = true AND prefs.frequency <> 'off' AND m.score >= prefs.minimum_score
            ON CONFLICT (idempotency_key) DO NOTHING
        """)
        flag_queued = text("""
            UPDATE public.job_matches m SET notification_eligible = true
            WHERE m.profile_id = CAST(:profile_id AS uuid)
              AND m.job_id = ANY(CAST(:new_job_ids AS uuid[]))
              AND EXISTS (SELECT 1 FROM public.notification_outbox o
                          WHERE o.idempotency_key = 'match:' || m.profile_id::text || ':' || m.job_id::text)
        """)
        with self.engine.begin() as connection:
            current = connection.execute(lock_profile, {"profile_id": profile_id,
                                                        "config_version": config_version}).first()
            if current is None:
                return False
            connection.execute(delete, {"profile_id": profile_id, "job_ids": job_ids})
            self._persist_matches(connection, matches)
            if new_job_ids:
                connection.execute(enqueue, {"profile_id": profile_id, "new_job_ids": new_job_ids})
                connection.execute(flag_queued, {"profile_id": profile_id, "new_job_ids": new_job_ids})
        return True

    def claim_notification_digest(self) -> ClaimedNotificationDigest | None:
        """Claim one user's due digest and its outbox items in a short transaction."""
        retry_batch = text("""
            SELECT b.id, b.user_id, b.idempotency_key, b.attempt_count, u.email
            FROM public.notification_batches b
            JOIN auth.users u ON u.id = b.user_id
            JOIN public.notification_preferences p ON p.user_id = b.user_id
            WHERE b.status IN ('pending','claimed') AND b.next_attempt_at <= now()
              AND (b.status = 'pending' OR b.lease_until <= now()) AND b.attempt_count < 8
              AND p.enabled AND p.frequency <> 'off'
              AND (p.paused_until IS NULL OR p.paused_until <= now())
              AND (p.quiet_start IS NULL OR p.quiet_end IS NULL OR
                   CASE WHEN p.quiet_start < p.quiet_end
                     THEN (now() AT TIME ZONE p.timezone)::time NOT BETWEEN p.quiet_start AND p.quiet_end
                     ELSE (now() AT TIME ZONE p.timezone)::time >= p.quiet_end
                          AND (now() AT TIME ZONE p.timezone)::time < p.quiet_start
                   END)
            ORDER BY b.next_attempt_at, b.created_at
            FOR UPDATE OF b, p SKIP LOCKED
            LIMIT 1
        """)
        claim_batch = text("""
            UPDATE public.notification_batches SET status = 'claimed', attempt_count = attempt_count + 1,
                lease_until = now() + interval '5 minutes', last_error = NULL
            WHERE id = CAST(:batch_id AS uuid)
            RETURNING id, user_id, idempotency_key, attempt_count
        """)
        due_user = text("""
            SELECT p.user_id, p.max_jobs_per_digest, u.email
            FROM public.notification_preferences p
            JOIN auth.users u ON u.id = p.user_id
            WHERE p.enabled AND p.frequency <> 'off'
              AND (p.paused_until IS NULL OR p.paused_until <= now())
              AND (p.quiet_start IS NULL OR p.quiet_end IS NULL OR
                   CASE WHEN p.quiet_start < p.quiet_end
                     THEN (now() AT TIME ZONE p.timezone)::time NOT BETWEEN p.quiet_start AND p.quiet_end
                     ELSE (now() AT TIME ZONE p.timezone)::time >= p.quiet_end
                          AND (now() AT TIME ZONE p.timezone)::time < p.quiet_start
                   END)
              AND EXISTS (SELECT 1 FROM public.notification_outbox o
                          WHERE o.user_id = p.user_id AND o.batch_id IS NULL AND o.status = 'pending'
                            AND o.next_attempt_at <= now())
            ORDER BY (SELECT min(o.created_at) FROM public.notification_outbox o
                      WHERE o.user_id = p.user_id AND o.batch_id IS NULL AND o.status = 'pending'
                        AND o.next_attempt_at <= now())
            FOR UPDATE OF p SKIP LOCKED
            LIMIT 1
        """)
        items_for_user = text("""
            SELECT id FROM public.notification_outbox
            WHERE user_id = CAST(:user_id AS uuid) AND batch_id IS NULL AND status = 'pending'
              AND next_attempt_at <= now()
            ORDER BY next_attempt_at, created_at, id
            FOR UPDATE SKIP LOCKED
            LIMIT :limit
        """)
        create_batch = text("""
            INSERT INTO public.notification_batches (user_id, idempotency_key, status, attempt_count, lease_until)
            VALUES (CAST(:user_id AS uuid), :idempotency_key, 'claimed', 1, now() + interval '5 minutes')
            RETURNING id, user_id, idempotency_key, attempt_count
        """)
        attach_items = text("""
            UPDATE public.notification_outbox SET batch_id = CAST(:batch_id AS uuid), status = 'claimed',
                attempt_count = attempt_count + 1, lease_until = now() + interval '5 minutes'
            WHERE id = ANY(CAST(:outbox_ids AS uuid[]))
        """)
        select_items = text("""
            SELECT id, payload FROM public.notification_outbox
            WHERE batch_id = CAST(:batch_id AS uuid)
            ORDER BY created_at, id
        """)

        with self.engine.begin() as connection:
            existing = connection.execute(retry_batch).mappings().first()
            if existing:
                claimed = connection.execute(claim_batch, {"batch_id": existing["id"]}).mappings().one()
                recipient = existing["email"]
            else:
                user = connection.execute(due_user).mappings().first()
                if not user:
                    return None
                rows = connection.execute(items_for_user, {"user_id": user["user_id"],
                                                           "limit": user["max_jobs_per_digest"]}).all()
                if not rows:
                    return None
                batch_key = f"digest:{uuid4()}"
                claimed = connection.execute(create_batch, {"user_id": user["user_id"],
                                                            "idempotency_key": batch_key}).mappings().one()
                outbox_ids = [row[0] for row in rows]
                connection.execute(attach_items, {"batch_id": claimed["id"], "outbox_ids": outbox_ids})
                recipient = user["email"]
            items = connection.execute(select_items, {"batch_id": claimed["id"]}).mappings().all()
            return ClaimedNotificationDigest(
                str(claimed["id"]), claimed["idempotency_key"], claimed["attempt_count"], recipient,
                tuple(NotificationDigestItem(str(row["id"]), row["payload"]) for row in items),
            )

    def finish_notification_digest(self, batch_id: str, *, attempt_count: int, accepted: bool,
                                   provider: str, provider_message_id: str | None = None,
                                   error_category: str | None = None) -> bool:
        """Finalize only the active lease attempt; retries reuse the persisted batch idempotency key."""
        if provider != "resend":
            raise ValueError("unsupported notification provider")
        if accepted and not provider_message_id:
            raise ValueError("accepted notification requires a provider message id")
        terminal = not accepted and attempt_count >= 8
        state = "accepted" if accepted else "failed" if terminal else "pending"
        batch_update = text("""
            UPDATE public.notification_batches SET status = :status, provider_message_id = :provider_message_id,
                last_error = :error_category, lease_until = NULL,
                next_attempt_at = CASE WHEN :accepted THEN next_attempt_at
                    ELSE now() + make_interval(secs => least(3600, power(2, attempt_count) * 60)::integer) END
            WHERE id = CAST(:batch_id AS uuid) AND status = 'claimed' AND attempt_count = :attempt_count
        """)
        item_update = text("""
            UPDATE public.notification_outbox SET status = :status, provider_message_id = :provider_message_id,
                last_error = :error_category, lease_until = NULL,
                next_attempt_at = CASE WHEN :accepted THEN next_attempt_at
                    ELSE now() + make_interval(secs => least(3600, power(2, attempt_count) * 60)::integer) END
            WHERE batch_id = CAST(:batch_id AS uuid)
        """)
        deliveries = text("""
            INSERT INTO public.notification_deliveries (outbox_id, provider, provider_message_id, state, details)
            SELECT id, :provider, :provider_message_id, :delivery_state,
                   CAST(:details AS jsonb)
            FROM public.notification_outbox WHERE batch_id = CAST(:batch_id AS uuid)
        """)
        with self.engine.begin() as connection:
            result = connection.execute(batch_update, {"batch_id": batch_id, "attempt_count": attempt_count,
                                                      "status": state, "accepted": accepted,
                                                      "provider_message_id": provider_message_id,
                                                      "error_category": error_category})
            if result.rowcount != 1:
                return False
            connection.execute(item_update, {"batch_id": batch_id, "status": state, "accepted": accepted,
                                             "provider_message_id": provider_message_id,
                                             "error_category": error_category})
            connection.execute(deliveries, {
                "batch_id": batch_id,
                "provider": provider,
                "provider_message_id": provider_message_id,
                "delivery_state": "accepted" if accepted else "failed",
                "details": json.dumps({"category": error_category} if error_category else {}),
            })
        return True

    def _persist_matches(self, connection: Any, matches: list[MatchResult]) -> int:
        if not matches:
            return 0
        urls = list(dict.fromkeys(match.job_key for match in matches))
        lookup = text("SELECT id, canonical_url FROM public.jobs WHERE canonical_url = ANY(:urls)")
        upsert = text("""
            INSERT INTO public.job_matches (
                user_id, profile_id, job_id, score, reasons, algorithm_version,
                profile_config_version, notification_eligible, matched_at
            ) VALUES (
                CAST(:user_id AS uuid), CAST(:profile_id AS uuid), CAST(:job_id AS uuid),
                :score, CAST(:reasons AS jsonb), :algorithm_version,
                :profile_config_version, false, :matched_at
            )
            ON CONFLICT (profile_id, job_id) DO UPDATE SET
                score = EXCLUDED.score,
                reasons = EXCLUDED.reasons,
                algorithm_version = EXCLUDED.algorithm_version,
                profile_config_version = EXCLUDED.profile_config_version,
                notification_eligible = false,
                matched_at = EXCLUDED.matched_at
        """)
        job_ids = {row["canonical_url"]: row["id"] for row in connection.execute(lookup, {"urls": urls}).mappings()}
        missing = sorted(set(urls) - set(job_ids))
        if missing:
            raise ValueError(f"cannot persist matches for jobs absent from the shared catalog: {missing[:3]}")
        for match in matches:
            connection.execute(upsert, {
                "user_id": match.user_id,
                "profile_id": match.profile_id,
                "job_id": job_ids[match.job_key],
                "score": match.score,
                "reasons": json.dumps(match.reasons, ensure_ascii=False),
                "algorithm_version": match.algorithm_version,
                "profile_config_version": match.profile_config_version,
                "notification_eligible": False,
                "matched_at": match.matched_at,
            })
        return len(matches)

    def start_matching_run(self, collection_run_id: str, *, profile_count: int, job_count: int) -> str:
        statement = text("""
            INSERT INTO public.matching_runs (collection_run_id, status, profile_count, job_count)
            VALUES (CAST(:collection_run_id AS uuid), 'running', :profile_count, :job_count)
            RETURNING id
        """)
        with self.engine.begin() as connection:
            run_id = connection.execute(statement, {"collection_run_id": collection_run_id,
                                                    "profile_count": profile_count,
                                                    "job_count": job_count}).scalar_one()
        return str(run_id)

    def finish_matching_run(self, run_id: str, *, status: str, match_count: int,
                            job_count: int | None = None,
                            error_category: str | None = None) -> None:
        if status not in {"succeeded", "failed"}:
            raise ValueError("matching run can finish only as succeeded or failed")
        statement = text("""
            UPDATE public.matching_runs SET status = :status, match_count = :match_count,
                job_count = COALESCE(:job_count, job_count),
                error_category = :error_category, finished_at = now()
            WHERE id = CAST(:run_id AS uuid) AND status = 'running'
        """)
        with self.engine.begin() as connection:
            result = connection.execute(statement, {"run_id": run_id, "status": status,
                                                    "match_count": match_count,
                                                    "job_count": job_count,
                                                    "error_category": error_category})
            if result.rowcount != 1:
                raise KeyError(f"matching run is missing or already finished: {run_id}")

    def schedule_source_queries(self, plans: list[PlannedQuery], *, next_eligible_at: datetime | None = None) -> int:
        if not plans:
            return 0
        when = next_eligible_at or datetime.now(UTC)
        statement = text("""
            INSERT INTO public.source_queries (id, source_id, parameters, priority, next_eligible_at)
            VALUES (:id, :source_id, CAST(:parameters AS jsonb), :priority, :next_eligible_at)
            ON CONFLICT (id) DO UPDATE SET
                source_id = EXCLUDED.source_id,
                parameters = EXCLUDED.parameters,
                priority = EXCLUDED.priority,
                updated_at = now()
        """)
        with self.engine.begin() as connection:
            for query in plans:
                connection.execute(statement, {
                    "id": query.id,
                    "source_id": query.source_id,
                    "parameters": json.dumps(dict(query.parameters), ensure_ascii=False),
                    "priority": query.priority,
                    "next_eligible_at": when,
                })
        return len(plans)

    def due_source_queries(self, *, now: datetime | None = None, limit: int = 100) -> list[dict[str, Any]]:
        if limit < 1 or limit > 1_000:
            raise ValueError("limit must be between 1 and 1000")
        statement = text("""
            SELECT id, source_id, parameters, priority, failure_count, last_success_at,
                   next_eligible_at, rate_limited_until
            FROM public.source_queries
            WHERE next_eligible_at <= :now
              AND (rate_limited_until IS NULL OR rate_limited_until <= :now)
              AND (disabled_until IS NULL OR disabled_until <= :now)
            ORDER BY priority DESC, next_eligible_at, id
            LIMIT :limit
        """)
        with self.engine.connect() as connection:
            return [dict(row) for row in connection.execute(statement, {"now": now or datetime.now(UTC),
                                                                        "limit": limit}).mappings()]

    def record_source_query_result(self, query_id: str, *, success: bool,
                                   next_eligible_at: datetime, rate_limited_until: datetime | None = None) -> None:
        now = datetime.now(UTC)
        statement = text("""
            UPDATE public.source_queries SET
                last_success_at = CASE WHEN :success THEN :now ELSE last_success_at END,
                failure_count = CASE WHEN :success THEN 0 ELSE failure_count + 1 END,
                next_eligible_at = :next_eligible_at,
                rate_limited_until = :rate_limited_until,
                disabled_until = CASE
                    WHEN :success THEN NULL
                    WHEN failure_count + 1 >= 5 THEN :now + interval '1 hour'
                    ELSE disabled_until
                END,
                updated_at = :now
            WHERE id = :query_id
        """)
        with self.engine.begin() as connection:
            result = connection.execute(statement, {"success": success, "now": now,
                                                    "next_eligible_at": next_eligible_at,
                                                    "rate_limited_until": rate_limited_until,
                                                    "query_id": query_id})
            if result.rowcount != 1:
                raise KeyError(f"unknown source query: {query_id}")


def _profile_from_row(row: Any) -> SearchProfile:
    def sequence(name: str) -> tuple:
        return tuple(row[name] or ())

    return SearchProfile(
        id=str(row["id"]), user_id=str(row["user_id"]), name=row["name"],
        target_titles=sequence("target_titles"), required_skills=sequence("required_skills"),
        preferred_skills=sequence("preferred_skills"), excluded_keywords=sequence("excluded_keywords"),
        locations=sequence("locations"), work_modes=tuple(WorkMode(item) for item in sequence("work_modes")),
        employment_types=sequence("employment_types"), preferred_companies=sequence("preferred_companies"),
        excluded_companies=sequence("excluded_companies"), min_experience=_optional_float(row["min_experience"]),
        max_experience=_optional_float(row["max_experience"]), min_salary=_optional_float(row["min_salary"]),
        max_salary=_optional_float(row["max_salary"]), salary_currency=row["salary_currency"],
        max_age_days=row["max_age_days"], min_score=row["min_score"], active=row["active"],
        config_version=row["config_version"],
    )


def _optional_float(value: Any) -> float | None:
    return None if value is None else float(value)


def _job_from_row(row: Any) -> Job:
    return Job(
        title=row["title"], company=row["company"], location=row["location"],
        link=row["canonical_url"], source="catalog", extra=row["description"] or "",
        min_exp=_optional_float(row["min_experience"]), max_exp=_optional_float(row["max_experience"]),
        salary=row["salary_text"] or "", salary_lpa=_optional_float(row["salary_min"]),
        country=row["country"], work_mode=WorkMode(row["work_mode"]),
        employment_type=row["employment_type"], skills=list(row["skills"] or ()),
        salary_currency=row["salary_currency"], salary_period=row["salary_period"],
        posted_at=row["posted_at"], first_discovered_at=row["first_discovered_at"],
        last_observed_at=row["last_observed_at"], last_verified_at=row["last_verified_at"],
        source_confidence=_optional_float(row["source_confidence"]), status=JobStatus(row["status"]),
    )


def _job_values(job: Job, now: datetime) -> dict[str, Any]:
    return {
        "canonical_url": job.link_key,
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "country": job.country,
        "description": job.extra or None,
        "work_mode": job.work_mode.value,
        "employment_type": job.employment_type,
        "min_experience": job.min_exp,
        "max_experience": job.max_exp,
        "skills": job.skills,
        "salary_text": job.salary or None,
        "salary_min": job.salary_lpa,
        "salary_max": None,
        "salary_currency": job.salary_currency or ("INR" if job.salary_lpa is not None else None),
        "salary_period": job.salary_period,
        "posted_at": job.posted_at,
        "first_discovered_at": job.first_discovered_at,
        "last_observed_at": now,
        "last_verified_at": job.last_verified_at,
        "source_confidence": job.source_confidence,
        "status": job.status.value,
    }
