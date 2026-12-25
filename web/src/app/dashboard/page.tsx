import Link from "next/link";
import { redirect } from "next/navigation";
import { createProfile, deleteProfile, updateProfile } from "@/app/dashboard/actions";
import { signOut } from "@/app/auth/actions";
import { createClient } from "@/lib/supabase/server";

type Profile = {
  id: string; name: string; target_titles: string[]; required_skills: string[]; preferred_skills: string[];
  excluded_keywords: string[]; locations: string[]; work_modes: string[]; employment_types: string[];
  preferred_companies: string[]; excluded_companies: string[]; min_experience: number | null;
  max_experience: number | null; min_salary: number | null; max_salary: number | null;
  salary_currency: string | null; max_age_days: number | null; min_score: number; active: boolean; config_version: number;
};

function joined(values: string[] | null) { return (values ?? []).join(", "); }
function field(label: string, name: string, value: string, hint?: string) {
  return <label>{label}<input name={name} defaultValue={value} />{hint && <span className="hint">{hint}</span>}</label>;
}

function ProfileForm({ profile }: { profile?: Profile }) {
  const action = profile ? updateProfile : createProfile;
  return <form action={action} className="form">
    {profile && <input type="hidden" name="profile_id" value={profile.id} />}
    {field("Profile name", "name", profile?.name ?? "")}
    {field("Target job titles", "target_titles", joined(profile?.target_titles ?? []), "Up to 10, separated by commas.")}
    {field("Required skills", "required_skills", joined(profile?.required_skills ?? []), "Up to 20. Jobs missing these are filtered out.")}
    {field("Preferred skills", "preferred_skills", joined(profile?.preferred_skills ?? []), "Up to 20.")}
    {field("Locations", "locations", joined(profile?.locations ?? []), "Leave empty to include any location.")}
    {field("Work modes", "work_modes", joined(profile?.work_modes ?? []), "remote, hybrid, onsite, or unknown.")}
    {field("Employment types", "employment_types", joined(profile?.employment_types ?? []))}
    {field("Exclude keywords", "excluded_keywords", joined(profile?.excluded_keywords ?? []))}
    {field("Preferred companies", "preferred_companies", joined(profile?.preferred_companies ?? []))}
    {field("Excluded companies", "excluded_companies", joined(profile?.excluded_companies ?? []))}
    <div className="profile-grid">
      {field("Min experience (years)", "min_experience", profile?.min_experience?.toString() ?? "")}
      {field("Max experience (years)", "max_experience", profile?.max_experience?.toString() ?? "")}
      {field("Min salary", "min_salary", profile?.min_salary?.toString() ?? "")}
      {field("Max salary", "max_salary", profile?.max_salary?.toString() ?? "")}
      {field("Salary currency", "salary_currency", profile?.salary_currency ?? "INR")}
      {field("Maximum posting age (days)", "max_age_days", profile?.max_age_days?.toString() ?? "30")}
      {field("Minimum match score", "min_score", profile?.min_score?.toString() ?? "0")}
    </div>
    <label className="check"><span><input type="checkbox" name="active" defaultChecked={profile?.active ?? true} /> Active profile</span></label>
    <button className="button" type="submit">{profile ? "Save changes" : "Create profile"}</button>
    {profile && <button className="button danger" formAction={deleteProfile} formNoValidate name="profile_id" value={profile.id}>Delete profile</button>}
  </form>;
}

export default async function DashboardPage({ searchParams }: { searchParams: Promise<{ notice?: string }> }) {
  const { notice } = await searchParams;
  const supabase = await createClient();
  const { data: identity } = await supabase.auth.getClaims();
  if (typeof identity?.claims?.sub !== "string") redirect("/login");
  const { data, error } = await supabase.from("search_profiles").select("*").order("created_at", { ascending: true });
  const profiles = (data ?? []) as Profile[];
  return <main className="shell">
    <header className="topbar"><Link className="brand" href="/">Job Alert</Link><nav className="nav"><Link href="/dashboard">Profiles</Link><Link href="/jobs">Matched jobs</Link><Link href="/saved">Saved</Link><Link href="/applications">Applications</Link><Link href="/notifications">Email settings</Link><form action={signOut}><button className="button secondary" type="submit">Log out</button></form></nav></header>
    <section className="dashboard-head"><div><p className="eyebrow">Your searches</p><h1>Search profiles</h1><p className="muted">Set your role, skills, location, and work preferences.</p></div></section>
    {notice && <p className="success" role="status">{notice}</p>}
    {error && <p className="error" role="alert">Search profiles could not be loaded: {error.message}</p>}
    <section className="profile-grid" aria-label="Search profiles">
      {profiles.map((profile) => <article className="card profile-card" key={profile.id}>
        <div className="dashboard-head"><div><h2>{profile.name}</h2><p className="muted">Settings version {profile.config_version}</p></div><span className={`status${profile.active ? "" : " off"}`}>{profile.active ? "Active" : "Paused"}</span></div>
        <ProfileForm profile={profile} />
      </article>)}
      {profiles.length < 3 && <article className="card profile-card"><h2>New search</h2><p className="muted">You can keep up to three profiles active at once.</p><ProfileForm /></article>}
    </section>
  </main>;
}
