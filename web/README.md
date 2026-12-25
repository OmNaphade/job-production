# Job Alert web application

The Next.js application uses cookie-backed Supabase Auth. Profile, match, saved-job, and application
queries run with the signed-in user's publishable key and rely on PostgreSQL Row Level Security.
The Resend webhook route uses a server-only Supabase service role key after verifying the raw
request body signature; it stores event IDs idempotently and updates delivery records.

## Local setup

1. Install Node.js 20.9 or later.
2. Copy `.env.example` to `.env.local` and set the Supabase project URL, publishable key, and site
   URL.
3. Apply `../job-bot/database/migrations/0001_core.sql` and then
   `../job-bot/database/migrations/0002_notification_webhooks.sql` to a new Supabase project.
4. Add `http://localhost:3000/auth/confirm` to the Supabase Auth redirect allow-list. Set the
   production site URL and confirmation callback for deployed environments.
5. Run `npm install`, then `npm run dev`.

Use `npm run typecheck`, `npm run lint`, and `npm run build` before deployment. Signup requires the
project's email confirmation flow to be enabled and configured. Google sign-in, password reset,
deployment, and cross-user RLS verification still need to be configured and tested in a real
Supabase project. Email delivery also needs a verified sender domain and the Resend worker settings
documented in `../job-bot/database/README.md`.

Set `SUPABASE_SERVICE_ROLE_KEY` and `RESEND_WEBHOOK_SECRET` only in the server deployment
environment. Register `https://<site>/api/webhooks/resend` with Resend for email sent, delivered,
delayed, bounced, complained, failed, and suppressed events. The endpoint verifies Svix headers
against the untouched request body before recording events. Bounce and complaint events disable
email notifications for the affected user. The service role key must never use a `NEXT_PUBLIC_`
prefix.
