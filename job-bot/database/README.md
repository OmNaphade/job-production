# Database foundation

`migrations/0001_core.sql` creates the first Supabase PostgreSQL schema for the shared job catalog,
private profile/match/activity records, notification outbox, and worker coordination. It is intended
for a new Supabase project and must be reviewed and applied through the normal staging migration flow.
Apply `migrations/0002_notification_webhooks.sql` after it to add verified, idempotent Resend event
handling and reconciliation for events that arrive before the worker stores the provider message ID.

The migration enables RLS on every table. Authenticated users can read the shared job catalog and
only access rows keyed to their `auth.uid()`. Catalog writes, match writes, notification dispatch,
and worker coordination are reserved for trusted server/worker credentials. The worker must use a
separate secret and must never expose it to the browser.

The web application is in `../web/`; its server-side cookie session uses the Supabase publishable
key and relies on RLS. The Python `jobalert.repository.PostgresRepository` uses a separate trusted
`DATABASE_URL` and provides worker-side operations for collection runs, normalized jobs, source
occurrences, active profile loading, match persistence, profile-versioned matching cursors, source
query state, and transactional notification batching. Keep both credentials server-side where
applicable.

The one-shot worker entry point is `python -m jobalert.worker`. It requires the schema to be
applied and always enables the public source allowlist. The worker collects, persists, loads active
profiles, matches and stores results. Each profile has a durable catalog cursor. Profile setting
changes reset that profile's cursor; successful matching writes advance it in batches of at most
2,000 catalog jobs per profile per run. First-time matches for newly discovered jobs are queued for
the user's configured delivery window. Run `python -m jobalert.notification_worker` separately to
claim one digest, send through Resend with a stable idempotency key, and record retry/delivery state.
Configure `RESEND_API_KEY`, `JOB_ALERT_FROM_EMAIL`, and `JOB_ALERT_SITE_URL` in the worker secret store.
The web deployment also needs server-only `SUPABASE_SERVICE_ROLE_KEY` and `RESEND_WEBHOOK_SECRET`
for `/api/webhooks/resend`. Bounce and complaint events disable email notifications for the affected
user.

Both migrations and the collection, profile, matching-cursor, notification-claim, delivery, and
webhook-idempotency paths were exercised against a disposable local PostgreSQL 18 cluster. This
validates local SQL behavior for those paths, but it does not validate Supabase configuration,
every repository operation, or access isolation between authenticated identities.

No Supabase staging project or credentials are configured in this workspace. Before production
use, apply the migrations to staging, validate every repository operation, and run RLS checks with
at least two authenticated users as described in `../docs/DEPLOYMENT_RELEASE_GATES.md`.
