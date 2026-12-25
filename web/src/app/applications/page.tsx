import Link from "next/link";
import { redirect } from "next/navigation";
import { updateApplication } from "@/app/jobs/actions";
import { type JobRow } from "@/components/job-card";
import { signOut } from "@/app/auth/actions";
import { createClient } from "@/lib/supabase/server";

type Application = { id: string; job_id: string; status: string; applied_at: string | null; notes: string | null; updated_at: string };
const STATUSES = ["saved", "applied", "interviewing", "offer", "rejected", "withdrawn"];

export default async function ApplicationsPage({ searchParams }: { searchParams: Promise<{ notice?: string }> }) {
  const { notice } = await searchParams;
  const supabase = await createClient();
  const { data: claims } = await supabase.auth.getClaims();
  if (typeof claims?.claims?.sub !== "string") redirect("/login");
  const { data, error } = await supabase.from("applications").select("id,job_id,status,applied_at,notes,updated_at").order("updated_at", { ascending: false }).limit(100);
  const applications = (data ?? []) as Application[];
  const ids = [...new Set(applications.map((row) => row.job_id))];
  const { data: jobData } = ids.length ? await supabase.from("jobs").select("id,title,company,location,canonical_url,description,salary_text,posted_at,status").in("id", ids) : { data: [] };
  const jobs = new Map(((jobData ?? []) as JobRow[]).map((job) => [job.id, job]));
  return <main className="shell">
    <header className="topbar"><Link className="brand" href="/">Job Alert</Link><nav className="nav"><Link href="/dashboard">Profiles</Link><Link href="/jobs">Matched jobs</Link><Link href="/saved">Saved</Link><Link href="/applications">Applications</Link><Link href="/notifications">Email settings</Link><form action={signOut}><button className="button secondary" type="submit">Log out</button></form></nav></header>
    <section className="dashboard-head"><div><p className="eyebrow">Your progress</p><h1>Applications</h1><p className="muted">Track where each opportunity stands.</p></div></section>
    {notice && <p className="success" role="status">{notice === "tracking-started" ? "Application tracking started." : notice === "updated" ? "Application updated." : notice === "update-failed" ? "Application could not be updated." : notice}</p>}
    {error && <p className="error" role="alert">Applications could not be loaded: {error.message}</p>}
    <section className="application-list">{applications.map((application) => {
      const job = jobs.get(application.job_id);
      if (!job) return null;
      return <article className="card application-card" key={application.id}><div><p className="eyebrow">{job.company} · {job.location}</p><h2><a href={job.canonical_url} target="_blank" rel="noreferrer">{job.title}</a></h2>{application.applied_at && <p className="muted">Applied {new Date(application.applied_at).toLocaleDateString("en", { dateStyle: "medium", timeZone: "UTC" })}</p>}</div>
        <form action={updateApplication} className="form"><input type="hidden" name="job_id" value={job.id} /><label>Status<select name="status" defaultValue={application.status}>{STATUSES.map((status) => <option key={status} value={status}>{status[0].toUpperCase() + status.slice(1)}</option>)}</select></label><label>Notes<textarea name="notes" defaultValue={application.notes ?? ""} maxLength={4000} /></label><button className="button" type="submit">Save update</button></form>
      </article>;
    })}</section>
    {!error && applications.length === 0 && <section className="card"><h2>No applications tracked</h2><p className="muted">Start tracking from a job match when you apply.</p><Link className="button" href="/jobs">View matches</Link></section>}
  </main>;
}
