# Job Alert 2.0 implementation status

This checklist tracks the supplied `PLAN.md`. A checked item has code or documentation in this
repository; it does not imply cloud deployment or a release gate passed.

## Phase 0: Architecture and feasibility

- [x] Initial source access and redistribution review documented in `docs/SOURCE_ACCESS_REVIEW.md`.
- [ ] Written permissions/licences for sources marked conditional or hold.
- [x] Fail-closed public-worker source allowlist implemented in `jobalert/source_policy.py`.
- [x] Initial database schema and ownership/RLS design documented in `database/`.
- [ ] Cloud deployment, cost model, backup and recovery plans validated against real accounts.
- [ ] Migration strategy validated against staging.

## Phase 1: Core engine refactoring

- [x] Reusable normalized job model with explicit unknowns and lifecycle metadata.
- [x] Source identity and Greenhouse/Lever/Ashby external posting IDs.
- [x] Shared collection orchestration distinguishes empty success from source failure.
- [x] Canonical URL deduplication retains source occurrences and avoids uncertain title/company merges.
- [x] Deterministic profile-specific eligibility, scoring, and match explanations.
- [x] Shared source-query planning groups normalized title/location requirements.
- [ ] Wire PostgreSQL repository methods into the worker and validate persistence in staging.

## Phase 2: Database and authentication

- [x] Initial PostgreSQL schema, indexes, constraints, and RLS policies.
- [x] Profile ownership and three-active-profile database guard.
- [x] SQLAlchemy/psycopg repository methods for catalog, source occurrences, profiles, matches, and
  source-query state; offline contract tests pass.
- [x] One-shot worker orchestration persists collection and matching outcomes.
- [ ] Validate repository SQL, migration, and RLS against PostgreSQL staging.
- [ ] Supabase Auth integration, profile CRUD API, and multi-identity RLS integration tests.

## Phases 3–7

- [ ] Persisted/incremental matching and matching quality evaluation dataset.
- [x] Add the initial labeled matching evaluation dataset and Precision@10 check.
- [ ] Persist incremental matching across profile changes and newly collected jobs.
- [ ] Next.js web experience, user-facing APIs, saved jobs and application tracker.
- [ ] Durable notification dispatcher, Resend integration, scheduling and delivery webhooks.
- [ ] Cloud deployment, CI/CD, monitoring, backup/recovery and performance release gates.
- [ ] Private beta and measured acceptance targets.

## Current validation constraints

- The complete test suite passes locally: 80 tests.
- Ruff and Python byte-compilation pass.
- The PostgreSQL migration has not been run against a database.
- There is no configured Supabase, Resend, Vercel, or Railway environment in this workspace.

See the workspace-root `IMPLEMENTATION_PROGRESS.md` for the recovery checklist and next task.
