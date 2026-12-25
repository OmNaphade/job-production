import Link from "next/link";
import { redirect } from "next/navigation";
import { completeOnboarding } from "@/app/dashboard/actions";
import { createClient } from "@/lib/supabase/server";

export const dynamic = "force-dynamic";

export default async function OnboardingPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const supabase = await createClient();
  const { data: claims } = await supabase.auth.getClaims();
  if (typeof claims?.claims?.sub !== "string") redirect("/login");
  const { data: profiles, error: profileError } = await supabase.from("search_profiles").select("id").limit(1);
  if (profileError) throw new Error("Search profile setup is temporarily unavailable.");
  if (profiles?.length) redirect("/dashboard");
  const { error } = await searchParams;
  return <main className="shell"><header className="topbar"><Link className="brand" href="/">Job Alert</Link><span className="muted">Step 1 of 1 · Your first search</span></header>
    <section className="auth-wrap card"><p className="eyebrow">Let’s set up your search</p><h1>What kind of work are you looking for?</h1><p className="muted">Add a role or required skill. You can refine the rest later.</p>
      {error && <p className="error" role="alert">{error}</p>}
      <form action={completeOnboarding} className="form">
        <label>Profile name<input name="name" required maxLength={100} placeholder="Backend developer" /></label>
        <label>Target job titles<input name="target_titles" required maxLength={1000} placeholder="Python Backend Developer, API Engineer" /><span className="hint">Up to 10 titles, separated by commas.</span></label>
        <label>Required skills<input name="required_skills" maxLength={2000} placeholder="Python, PostgreSQL" /><span className="hint">Up to 20. A job must mention each required skill.</span></label>
        <label>Preferred skills<input name="preferred_skills" maxLength={2000} placeholder="FastAPI, Docker" /><span className="hint">Up to 20.</span></label>
        <label>Preferred locations<input name="locations" maxLength={2000} placeholder="Pune, Remote" /><span className="hint">Leave empty to include any location.</span></label>
        <input type="hidden" name="active" value="on" />
        <input type="hidden" name="max_age_days" value="30" />
        <button className="button" type="submit">Save search profile</button>
      </form>
    </section>
  </main>;
}
