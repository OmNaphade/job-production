# Database foundation

`migrations/0001_core.sql` creates the first Supabase PostgreSQL schema for the shared job catalog,
private profile/match/activity records, notification outbox, and worker coordination. It is intended
for a new Supabase project and must be reviewed and applied through the normal staging migration flow.

The migration enables RLS on every table. Authenticated users can read the shared job catalog and
only access rows keyed to their `auth.uid()`. Catalog writes, match writes, notification dispatch,
and worker coordination are reserved for trusted server/worker credentials. The worker must use a
separate secret and must never expose it to the browser.

The web application is in `../web/`; its server-side cookie session uses the Supabase publishable
key and relies on RLS. The Python `jobalert.repository.PostgresRepository` uses a separate trusted
`DATABASE_URL` and provides worker-side operations for collection runs, normalized jobs, source
occurrences, active profile loading, match persistence, profile-versioned matching cursors, and
source-query state. Keep both credentials server-side where applicable.

The one-shot worker entry point is `python -m jobalert.worker`. It requires the schema to be
applied and always enables the public source allowlist. The worker collects, persists, loads active
profiles, matches and stores results. Each profile has a durable catalog cursor. Profile setting
changes reset that profile's cursor; successful matching writes advance it in batches of at most
2,000 catalog jobs per profile per run. It does not send notifications.

The migration has not been applied and repository SQL/RLS have not been exercised against a live
database or authenticated identities. Offline contract tests do not replace staging integration
tests. Validate the migration and every repository operation in a Supabase staging project before
production use.
