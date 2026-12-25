import Link from "next/link";
import { redirect } from "next/navigation";
import { saveNotificationPreferences } from "@/app/notifications/actions";
import { signOut } from "@/app/auth/actions";
import { createClient } from "@/lib/supabase/server";

type Preferences = { enabled: boolean; frequency: string; delivery_time: string; timezone: string; minimum_score: number; max_jobs_per_digest: number; quiet_start: string | null; quiet_end: string | null };

export default async function NotificationSettingsPage({ searchParams }: { searchParams: Promise<{ error?: string; notice?: string }> }) {
  const { error: noticeError, notice } = await searchParams;
  const supabase = await createClient();
  const { data: claims } = await supabase.auth.getClaims();
  if (typeof claims?.claims?.sub !== "string") redirect("/login");
  const { data, error } = await supabase.from("notification_preferences").select("enabled,frequency,delivery_time,timezone,minimum_score,max_jobs_per_digest,quiet_start,quiet_end").maybeSingle();
  const preferences = (data ?? { enabled: true, frequency: "daily", delivery_time: "09:00:00", timezone: "UTC", minimum_score: 0, max_jobs_per_digest: 20, quiet_start: null, quiet_end: null }) as Preferences;
  return <main className="shell">
    <header className="topbar"><Link className="brand" href="/">Job Alert</Link><nav className="nav"><Link href="/dashboard">Profiles</Link><Link href="/jobs">Matched jobs</Link><Link href="/saved">Saved</Link><Link href="/applications">Applications</Link><form action={signOut}><button className="button secondary" type="submit">Log out</button></form></nav></header>
    <section className="auth-wrap card"><p className="eyebrow">Delivery preferences</p><h1>Notification settings</h1><p className="muted">Choose when matched jobs arrive and how many can appear in a digest.</p>
      {error && <p className="error" role="alert">Settings could not be loaded: {error.message}</p>}
      {noticeError && <p className="error" role="alert">{noticeError.replaceAll("+", " ")}</p>}
      {notice === "saved" && <p className="success" role="status">Notification settings saved.</p>}
      <form action={saveNotificationPreferences} className="form">
        <label><span><input type="checkbox" name="enabled" defaultChecked={preferences.enabled} /> Email notifications enabled</span></label>
        <label>Frequency<select name="frequency" defaultValue={preferences.frequency}><option value="instant">As matches arrive</option><option value="daily">Daily digest</option><option value="weekly">Weekly digest</option><option value="off">Off</option></select></label>
        <label>Delivery time<input name="delivery_time" type="time" defaultValue={preferences.delivery_time.slice(0, 5)} required /></label>
        <label>Timezone<input name="timezone" defaultValue={preferences.timezone} required maxLength={100} /><span className="hint">Use an IANA timezone, such as Asia/Kolkata.</span></label>
        <label>Minimum match score<input name="minimum_score" type="number" min={0} max={100} defaultValue={preferences.minimum_score} required /></label>
        <label>Maximum jobs per digest<input name="max_jobs_per_digest" type="number" min={1} max={100} defaultValue={preferences.max_jobs_per_digest} required /></label>
        <fieldset className="form"><legend>Quiet hours (optional)</legend><label>Start<input name="quiet_start" type="time" defaultValue={preferences.quiet_start?.slice(0, 5) ?? ""} /></label><label>End<input name="quiet_end" type="time" defaultValue={preferences.quiet_end?.slice(0, 5) ?? ""} /></label></fieldset>
        <button className="button" type="submit">Save settings</button>
      </form>
    </section>
  </main>;
}
