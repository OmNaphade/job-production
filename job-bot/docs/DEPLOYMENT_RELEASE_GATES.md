# Deployment and release gates

This document turns the production plan into a reviewable checklist for the first hosted
environment. It does not claim that cloud services, provider permissions, or production controls
have been configured. Keep the product private until every required gate below has evidence.

## Deployment shape

- **Web:** deploy `web/` to Vercel. Use the production build from the root CI workflow and configure
  `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, `NEXT_PUBLIC_SITE_URL`,
  `SUPABASE_SERVICE_ROLE_KEY`, and `RESEND_WEBHOOK_SECRET` as environment-scoped secrets. Only the
  first three are browser-visible by design. Set auth callback URLs and the Resend webhook URL to
  the exact deployed domain.
- **Database/auth:** use Supabase PostgreSQL and Auth. Apply the two SQL migrations to a staging
  project first. Keep a separate worker database credential and web service-role secret. Never put
  either in client-prefixed variables, repository files, or build logs.
- **Workers:** build `job-bot/Dockerfile` from the `job-bot/` directory in Railway. Create separate
  scheduled services for `python -m jobalert.worker` and
  `python -m jobalert.notification_worker`. Configure the collection job every two hours and the
  notification dispatcher at a short bounded interval (initially every five minutes). Prevent
  overlapping runs for each service. The worker needs `DATABASE_URL`; the notification worker also
  needs `RESEND_API_KEY`, `JOB_ALERT_FROM_EMAIL`, and `JOB_ALERT_SITE_URL`.
- **Sources:** the public worker allowlist is fail-closed. Its currently approved set is Remote OK
  and Arbeitnow. Do not enable other sources until the access review records written permission or
  an approved access basis.

## Staging gate

1. Create isolated Supabase, Vercel, Railway, and Resend staging resources and use staging-only
   credentials and sender domains.
2. Apply migrations in order and record migration versions and rollback/restore instructions.
3. Verify signup, confirmation, login, password recovery, OAuth callback, profile CRUD, jobs,
   saved jobs, applications, notification preferences, and webhook signature handling.
4. Run the RLS checks with at least two authenticated users. Each user must be unable to read or
   change the other's profiles, matches, saved jobs, applications, and notification records.
5. Run the collection worker twice and verify catalog/source occurrence idempotency, matching
   cursor progress, recovery after a failed run, and no duplicate notification candidates.
6. Send a staging digest and exercise sent, delivered, bounced, complaint, delayed, and duplicate
   webhook events. Confirm bounce/complaint suppression and provider/database reconciliation.
7. Record job duration, rows processed, failures, retry counts, email delivery outcomes, and
   database/storage use. Configure provider budgets/alerts before production.

## Production release gate

- Source access review and written permissions are complete for every enabled source.
- Staging checks above pass, with evidence linked from the release record.
- CI passes on the release commit; migrations are reviewed and staged successfully.
- Production secrets are installed in the correct provider scopes and verified without printing
  values. Auth URLs, sender domain, webhook signing secret, and public site URL match production.
- Supabase automated backups/PITR settings and retention are confirmed from the actual project
  plan. Complete a restore drill into a separate project and record recovery time and data loss
  window. A backup setting without a successful restore is not a passed gate.
- Configure provider health alerts and an owner for Vercel errors, Railway failed/late schedules,
  Supabase database/backup health, and Resend delivery/bounce/complaint events. Keep a dashboard or
  runbook link with the release record.
- Exercise rollback: revert the app image/web release and document forward-only database migration
  recovery. Do not assume a destructive migration can be rolled back by code rollback.
- Measure representative signed-in page/API latency and worker duration at expected beta load;
  investigate slow queries and confirm indexes before inviting users.
- Enable the private beta only after the product acceptance targets in `PLAN.md` have measured
  results and no unresolved critical security findings remain.

## Operations and recovery

- Review failed/late worker schedules and provider events every day during beta. A successful
  process exit alone does not prove that jobs were collected or emails delivered.
- On a failed collection run, inspect Railway logs and database `collection_runs`/`source_fetches`;
  retry only after confirming the run is safe to repeat.
- On notification failure, inspect outbox and delivery state before retrying. Preserve the stable
  idempotency key and reconcile ambiguous provider acceptance before manually resending.
- For suspected cross-user exposure, disable affected routes/worker access, preserve logs, rotate
  exposed credentials, and follow `SECURITY.md` incident handling.
- Restore into an isolated project first, validate row counts and app access, then schedule any
  production cutover. Never test recovery by overwriting the only live database.

## Cost and capacity record

Before enabling production, record current plan prices and included quotas directly from the
selected providers, expected active users, database size, worker frequency/runtime, email volume,
and alert thresholds. Recheck the estimate after the first beta week using observed usage. Costs
cannot be validated from this repository because provider plans and usage are account-specific.
