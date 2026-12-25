import Link from "next/link";
import { redirect } from "next/navigation";
import { JobCard, type JobRow } from "@/components/job-card";
import { signOut } from "@/app/auth/actions";
import { createClient } from "@/lib/supabase/server";

type MatchRow = { job_id: string; score: number; reasons: string[]; matched_at: string };

export default async function JobsPage({ searchParams }: { searchParams: Promise<{ notice?: string }> }) {
  const { notice } = await searchParams;
  const supabase = await createClient();
  const { data: claims } = await supabase.auth.getClaims();
  if (typeof claims?.claims?.sub !== "string") redirect("/login");
  const { data: matches, error } = await supabase.from("job_matches").select("job_id,score,reasons,matched_at").order("matched_at", { ascending: false }).limit(100);
  const matchRows = (matches ?? []) as MatchRow[];
  const ids = [...new Set(matchRows.map((row) => row.job_id))];
  const { data: jobData } = ids.length ? await supabase.from("jobs").select("id,title,company,location,canonical_url,description,salary_text,posted_at,status").in("id", ids) : { data: [] };
  const jobs = new Map(((jobData ?? []) as JobRow[]).map((job) => [job.id, job]));
  return <main className="shell">
    <header className="topbar"><Link className="brand" href="/">Job Alert</Link><nav className="nav"><Link href="/dashboard">Profiles</Link><Link href="/jobs">Matched jobs</Link><Link href="/saved">Saved</Link><Link href="/applications">Applications</Link><Link href="/notifications">Email settings</Link><form action={signOut}><button className="button secondary" type="submit">Log out</button></form></nav></header>
    <section className="dashboard-head"><div><p className="eyebrow">Your matches</p><h1>Matched jobs</h1><p className="muted">Jobs are ordered by most recent match. Your profile match scores are relative fit scores.</p></div></section>
    {notice && <p className="success" role="status">{notice === "saved" ? "Job saved." : notice === "save-failed" ? "Job could not be saved." : notice === "application-failed" ? "Application tracking could not be started." : notice === "tracking-started" ? "Application tracking started." : notice}</p>}
    {error && <p className="error" role="alert">Matches could not be loaded: {error.message}</p>}
    <section className="job-list">{matchRows.map((match) => {
      const job = jobs.get(match.job_id);
      return job ? <JobCard key={`${match.job_id}-${match.matched_at}`} job={job} score={match.score} reasons={match.reasons} /> : null;
    })}</section>
    {!error && matchRows.length === 0 && <section className="card"><h2>No matches yet</h2><p className="muted">Create an active search profile and the worker will add matches after it runs.</p><Link className="button" href="/dashboard">Set up a profile</Link></section>}
  </main>;
}
