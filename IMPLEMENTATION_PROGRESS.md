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
- [x] Connect the workspace root to `OmNaphade/job-production`; commit `1d932c9` is on `main` and
  `origin/main` tracks the new repository.
- [x] Keep the worktree clean and the committed files free of unwanted references.

## Current task

No code task is in progress in this turn. Resume with the first incomplete plan item: validate
source access and redistribution assumptions, then implement durable PostgreSQL persistence for
collection queries and jobs. The existing migration is a schema artifact only and has not been
applied to a database.

## Remaining tasks

### Phase 0: feasibility

- [ ] Review source access, rate limits, attribution, retention, and redistribution permissions.
- [ ] Validate deployment, cost, backup/recovery, and migration plans against configured services.

### Phases 1–3: engine, database, and matching

- [ ] Add the PostgreSQL repository and persist source queries, collection runs, jobs, and source
  occurrences.
- [ ] Add Supabase Auth integration, profile CRUD, and multi-user RLS integration tests.
- [ ] Persist incremental matches and add the labeled matching evaluation dataset.

### Phases 4–7: product and production

- [ ] Build the Next.js application, onboarding, dashboard, profile editor, saved jobs, and
  application tracking.
- [ ] Implement durable notification claiming, digest delivery, provider tracking, and webhooks.
- [ ] Add deployment configuration, CI/CD, monitoring, backup/recovery, security, and performance
  release checks.
- [ ] Run the private beta and measure the acceptance criteria.

## Important implementation decisions

- Keep the current Python CLI and adapters working while extracting reusable engine behavior.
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
- No Supabase, Resend, Vercel, or Railway service credentials/configuration are available here, so
  authentication, delivery, staging, deployment, and production gates remain unverified.

## Validation results

- `python -m pytest -q`: **63 passed**.
- `python -m ruff check jobalert tests`: passed.
- `python -m compileall -q jobalert tests`: passed.
- `git diff --check`: passed before the workspace-root commit.
- Root repository: `main` at `1d932c9`, tracking `origin/main`; worktree was clean after push.
