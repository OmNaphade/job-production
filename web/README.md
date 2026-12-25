# Job Alert web application

The Next.js application uses cookie-backed Supabase Auth. Profile, match, saved-job, and application
queries run with the signed-in user's publishable key and rely on PostgreSQL Row Level Security.
There is no privileged database key in the web runtime.

## Local setup

1. Install Node.js 20.9 or later.
2. Copy `.env.example` to `.env.local` and set the Supabase project URL, publishable key, and site
   URL.
3. Apply `../job-bot/database/migrations/0001_core.sql` to a new Supabase project.
4. Add `http://localhost:3000/auth/confirm` to the Supabase Auth redirect allow-list. Set the
   production site URL and confirmation callback for deployed environments.
5. Run `npm install`, then `npm run dev`.

Use `npm run typecheck`, `npm run lint`, and `npm run build` before deployment. Signup requires the
project's email confirmation flow to be enabled and configured. Google sign-in, password reset,
deployment, and cross-user RLS verification still need to be configured and tested in a real
Supabase project.
