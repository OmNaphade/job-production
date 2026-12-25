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
- [x] Wire PostgreSQL repository methods into the one-shot worker.
- [ ] Validate worker persistence in PostgreSQL staging.

## Phase 2: Database and authentication

- [x] Initial PostgreSQL schema, indexes, constraints, and RLS policies.
- [x] Profile ownership and three-active-profile database guard.
- [x] SQLAlchemy/psycopg repository methods for catalog, source occurrences, profiles, matches, and
  source-query state; offline contract tests pass.
- [x] One-shot worker orchestration persists collection and matching outcomes.
- [ ] Validate repository SQL, migration, and RLS against PostgreSQL staging.
- [ ] Supabase Auth integration, profile CRUD API, and multi-identity RLS integration tests.
- [x] Next.js email authentication, confirmation callback, and RLS-backed search-profile CRUD.
- [ ] Multi-identity RLS integration tests against configured PostgreSQL staging.

## Phases 3–7

- [x] Persisted/incremental matching across profile updates and new jobs, using profile-versioned
  cursors and a bounded per-run backlog.
- [x] Add the initial labeled matching evaluation dataset and Precision@10 check.
- [x] Next.js foundation with cookie-backed authentication and profile dashboard/editor.
- [x] Matched-job discovery, saved jobs, and application status tracking.
- [ ] Guided onboarding and account recovery.
- [ ] Durable notification dispatcher, Resend integration, scheduling and delivery webhooks.
- [ ] Cloud deployment, CI/CD, monitoring, backup/recovery and performance release gates.
- [ ] Private beta and measured acceptance targets.

## Current validation constraints

- The complete test suite passes locally: 83 tests.
- Ruff and Python byte-compilation pass.
- Web lint, TypeScript typecheck, and production build pass.
- The PostgreSQL migration has not been run against a database.
- There is no configured Supabase, Resend, Vercel, or Railway environment in this workspace.

See the workspace-root `IMPLEMENTATION_PROGRESS.md` for the recovery checklist and next task.
