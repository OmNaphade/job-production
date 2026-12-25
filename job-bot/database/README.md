# Database foundation

`migrations/0001_core.sql` creates the first Supabase PostgreSQL schema for the shared job catalog,
private profile/match/activity records, notification outbox, and worker coordination. It is intended
for a new Supabase project and must be reviewed and applied through the normal staging migration flow.

The migration enables RLS on every table. Authenticated users can read the shared job catalog and
only access rows keyed to their `auth.uid()`. Catalog writes, match writes, notification dispatch,
and worker coordination are reserved for trusted server/worker credentials. The worker must use a
separate secret and must never expose it to the browser.

The schema currently provides database contracts only. This repository does not yet contain the
Next.js/Supabase server application or a configured Supabase project. The Python
`jobalert.repository.PostgresRepository` provides worker-side operations for collection runs,
normalized jobs, source occurrences, active profile loading, match persistence, and source-query
state. Configure `DATABASE_URL` with a PostgreSQL/psycopg URL and keep it server-side.

The one-shot worker entry point is `python -m jobalert.worker`. It requires the schema to be
applied and always enables the public source allowlist. The worker collects, persists, loads active
profiles, matches and stores results. It does not send notifications.

The migration has not been applied and repository SQL/RLS have not been exercised against a live
database or authenticated identities. Offline contract tests do not replace staging integration
tests. Validate the migration and every repository operation in a Supabase staging project before
production use.
