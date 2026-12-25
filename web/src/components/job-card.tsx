import { saveJob, trackApplication } from "@/app/jobs/actions";

export type JobRow = {
  id: string; title: string; company: string; location: string; canonical_url: string;
  description: string | null; salary_text: string | null; posted_at: string | null; status: string;
};

export function JobCard({ job, score, reasons }: { job: JobRow; score?: number; reasons?: string[] }) {
  return <article className="card job-card">
    <div className="job-title-row"><div><h2>{job.title}</h2><p className="job-meta">{job.company} · {job.location}</p></div>{score !== undefined && <span className="score">{score}<small> match</small></span>}</div>
    {job.salary_text && <p className="job-meta">Salary: {job.salary_text}</p>}
    {job.posted_at && <p className="job-meta">Posted {new Date(job.posted_at).toLocaleDateString("en", { dateStyle: "medium", timeZone: "UTC" })}</p>}
    {reasons?.length ? <ul className="reasons">{reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul> : null}
    {job.description && <details className="description"><summary>Job details</summary><p>{job.description.slice(0, 2400)}</p></details>}
    <div className="actions"><a className="button secondary" href={job.canonical_url} target="_blank" rel="noreferrer">View posting</a>
      <form action={saveJob}><input type="hidden" name="job_id" value={job.id} /><button className="button secondary" type="submit">Save job</button></form>
      <form action={trackApplication}><input type="hidden" name="job_id" value={job.id} /><button className="button" type="submit">Track application</button></form>
    </div>
  </article>;
}
