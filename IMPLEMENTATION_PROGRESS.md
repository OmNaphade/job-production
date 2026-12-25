# Implementation progress

This file is the recovery point for work in `job-bot/PLAN.md`. Verify each item against the code
before resuming; checked items describe local artifacts and do not imply production readiness.

## Completed

- [x] Read the implementation plan and map its phases to the existing Python repository.
- [x] Preserve the existing CLI and source adapters while extending the normalized job model.
- [x] Add source-level identity and Greenhouse, Lever, and Ashby external posting IDs.
- [x] Add shared collection orchestration with isolated source failures, empty-success reporting,
  canonical URL deduplication, and retained source occurrences.
- [x] Add deterministic per-profile eligibility, normalized scoring, explanations, and shared query
  planning.
- [x] Add offline tests for collection, matching, profile validation, and query planning.
- [x] Add the initial PostgreSQL schema, indexes, ownership constraints, RLS policies, and active
  profile limit in `job-bot/database/migrations/0001_core.sql`.
- [x] Review source access, published API limits, attribution, retention, and redistribution terms;
  record source-specific decisions in `job-bot/docs/SOURCE_ACCESS_REVIEW.md`.
- [x] Add a fail-closed public-worker source allowlist in `job-bot/jobalert/source_policy.py` and
  reject enabled sources that have not passed the review.
- [x] Add source-policy regression tests and preserve the existing pipeline test injection pattern.
- [x] Add the SQLAlchemy/psycopg `PostgresRepository` for collection writes, profile loading,
  idempotent match persistence, and source-query scheduling/results.
- [x] Add offline repository contract tests.
- [x] Add a one-shot worker that applies the source allowlist, collects and persists the shared
  catalog, loads active profiles, matches jobs, and records matching-run outcomes.
- [x] Add a labeled matching evaluation dataset and a Precision@10 regression check.
- [x] Add the initial Next.js web foundation with server-side, cookie-backed authentication.
- [x] Add signup, login, email confirmation, logout, and RLS-backed search-profile create/update/delete.
- [x] Increment search-profile configuration versions when profile settings change.
- [x] Add durable per-profile matching cursors that reset on configuration changes and advance after
  successful writes, with a 2,000-job per-profile run cap.
- [x] Add matched-job discovery, saved jobs, and application status tracking in the web app.
- [x] Connect the workspace root to `OmNaphade/job-production`; the workspace `main` branch tracks
  `origin/main`.
- [x] Keep implementation changes scoped to the plan and verify new files for unwanted references.

## Current task

Implement durable notification claiming and provider delivery. PostgreSQL staging validation remains
blocked on database credentials; keep it recorded for the first available configured staging
environment. Keep sources on hold until permissions noted in the source review are resolved.

## Remaining tasks

### Phase 0: feasibility

- [x] Complete the initial source access, rate-limit, attribution, retention, and redistribution
  review.
- [x] Add a fail-closed public-worker source allowlist based on that review.
- [ ] Obtain written permission/licences for source uses marked hold or conditional before launch.
- [ ] Validate deployment, cost, backup/recovery, and migration plans against configured services.

### Phases 1–3: engine, database, and matching

- [x] Add PostgreSQL repository methods for collection runs, jobs, source occurrences, active
  profiles, matches, and source-query state.
- [x] Add one-shot repository-backed worker orchestration and matching-run records.
- [x] Add a labeled matching evaluation dataset and a Precision@10 regression test.
- [x] Add SQL config-version increments for changed search-profile settings.
- [x] Build the Next.js foundation, email authentication, dashboard, and search-profile editor.
- [x] Add matched jobs, saved jobs, and application tracking screens.
- [ ] Add guided onboarding, Google sign-in, and account recovery.
- [x] Implement persisted incremental matching across profile updates and new jobs.
- [ ] Verify schema/query behavior in PostgreSQL staging.
- [ ] Add Supabase Auth integration, profile CRUD, and multi-user RLS integration tests.
- [ ] Persist incremental matches and add the labeled matching evaluation dataset.

### Phases 4–7: product and production

- [ ] Finish guided onboarding and account recovery.
- [ ] Implement durable notification claiming, digest delivery, provider tracking, and webhooks.
- [ ] Add deployment configuration, CI/CD, monitoring, backup/recovery, security, and performance
  release checks.
- [ ] Run the private beta and measure the acceptance criteria.

## Important implementation decisions

- Keep the current Python CLI and adapters working while extracting reusable engine behavior.
- A production run must explicitly opt in to the source allowlist. It currently permits only Remote
  OK and Arbeitnow. Himalayas remains held until its adapter uses the documented apply-link field.
- Worker persistence uses SQLAlchemy with psycopg and a server-side `DATABASE_URL`; PostgreSQL owns
  RLS and the worker uses a trusted credential.
- Use canonical URL equality for shared catalog deduplication and retain source occurrences; do not
  merge uncertain postings by title/company heuristics.
- Keep missing job data explicitly unknown. Match scores are deterministic relative scores, and
  match logic does not send notifications.
- Keep browser-facing operations in the planned web application; worker/database writes use trusted
  server credentials.
- The outer workspace is the Git root. The former nested Git metadata is archived under the outer
  `.git` directory, and the active `main` branch tracks the new remote.
- `job-bot/PLAN.md` remains local and excluded from commits. The implementation files committed to
  the remote were checked for unwanted references.

## Errors and unresolved blockers

- The initial test run could not collect because `feedparser` was absent. Declared development
  dependencies were installed, and the complete suite then passed.
- Pytest temporary/cache paths required elevated filesystem access on this Windows environment.
- The PostgreSQL migration has not been executed or checked against a live database.
- Repository SQL is covered by offline contract tests, not live PostgreSQL integration tests.
- The labeled evaluation set is synthetic and small; its Precision@10 check is a regression guard,
  not a user-quality estimate.
- Web auth/profile flow builds and type-checks locally, but Supabase integration cannot be exercised
  without project credentials and the migration applied to a configured project.
- Saved-job and application routes pass local build/type/lint checks; RLS behavior remains unverified
  until the schema is installed in staging.
- Written source permissions/licences remain unresolved for Greenhouse, Lever, Ashby, Jooble,
  Adzuna, Himalayas, and the feed sources marked hold. The public allowlist prevents unresolved
  sources from running in production.
- No Supabase, Resend, Vercel, or Railway service credentials/configuration are available here, so
  authentication, delivery, staging, deployment, and production gates remain unverified.

## Validation results

- `python -m pytest -q`: **83 passed**.
- `python -m ruff check .`: passed.
- `python -m compileall -q jobalert tests`: passed.
- `npm run typecheck` in `web/`: passed.
- `npm run lint` in `web/`: passed.
- `npm run build` in `web/`: passed (Next.js 16.5.3).
- `npm install` in `web/`: completed; audit reported zero vulnerabilities.
- `git diff --check`: passed before the workspace-root commit.
- Root repository: `main` tracks `origin/main`; implementation commit `1171566` is pushed to
  `https://github.com/OmNaphade/job-production.git`.
  `https://github.com/OmNaphade/job-production.git`.
