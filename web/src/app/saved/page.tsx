import Link from "next/link";
import { redirect } from "next/navigation";
import { removeSavedJob } from "@/app/jobs/actions";
import { type JobRow } from "@/components/job-card";
import { signOut } from "@/app/auth/actions";
import { createClient } from "@/lib/supabase/server";

type SavedRow = { job_id: string; created_at: string };

export default async function SavedJobsPage({ searchParams }: { searchParams: Promise<{ notice?: string }> }) {
  const { notice } = await searchParams;
  const supabase = await createClient();
  const { data: claims } = await supabase.auth.getClaims();
  if (typeof claims?.claims?.sub !== "string") redirect("/login");
  const { data, error } = await supabase.from("saved_jobs").select("job_id,created_at").order("created_at", { ascending: false }).limit(100);
  const saved = (data ?? []) as SavedRow[];
  const ids = saved.map((row) => row.job_id);
  const { data: jobData } = ids.length ? await supabase.from("jobs").select("id,title,company,location,canonical_url,description,salary_text,posted_at,status").in("id", ids) : { data: [] };
  const jobs = new Map(((jobData ?? []) as JobRow[]).map((job) => [job.id, job]));
  return <main className="shell">
    <header className="topbar"><Link className="brand" href="/">Job Alert</Link><nav className="nav"><Link href="/dashboard">Profiles</Link><Link href="/jobs">Matched jobs</Link><Link href="/saved">Saved</Link><Link href="/applications">Applications</Link><Link href="/notifications">Email settings</Link><form action={signOut}><button className="button secondary" type="submit">Log out</button></form></nav></header>
    <section className="dashboard-head"><div><p className="eyebrow">Your shortlist</p><h1>Saved jobs</h1><p className="muted">Keep roles here while you decide what to do next.</p></div></section>
    {notice && <p className="success" role="status">{notice === "removed" ? "Job removed from saved jobs." : notice === "remove-failed" ? "Job could not be removed." : notice}</p>}
    {error && <p className="error" role="alert">Saved jobs could not be loaded: {error.message}</p>}
    <section className="job-list">{saved.map(({ job_id }) => {
      const job = jobs.get(job_id);
      return job ? <article className="card job-card" key={job.id}><h2>{job.title}</h2><p className="job-meta">{job.company} · {job.location}</p>{job.salary_text && <p className="job-meta">Salary: {job.salary_text}</p>}<div className="actions"><a className="button secondary" href={job.canonical_url} target="_blank" rel="noreferrer">View posting</a><form action={removeSavedJob}><input type="hidden" name="job_id" value={job.id} /><button className="button danger" type="submit">Remove saved job</button></form></div></article> : null;
    })}</section>
    {!error && saved.length === 0 && <section className="card"><h2>No saved jobs yet</h2><p className="muted">Save a match to keep it on your shortlist.</p><Link className="button" href="/jobs">View matches</Link></section>}
  </main>;
}
