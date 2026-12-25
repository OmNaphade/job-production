import Link from "next/link";
import { redirect } from "next/navigation";
import { updatePassword } from "@/app/auth/actions";
import { createClient } from "@/lib/supabase/server";

export const dynamic = "force-dynamic";

export default async function UpdatePasswordPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const supabase = await createClient();
  const { data } = await supabase.auth.getClaims();
  if (typeof data?.claims?.sub !== "string") redirect("/login");
  const { error } = await searchParams;
  return <main className="shell"><div className="auth-wrap"><Link className="brand" href="/">Job Alert</Link><section className="card" style={{ marginTop: 22 }}>
    <p className="eyebrow">Account recovery</p><h1>Choose a new password</h1>
    {error && <p className="error" role="alert">{error}</p>}
    <form action={updatePassword} className="form"><label>New password<input name="password" type="password" autoComplete="new-password" required minLength={8} maxLength={128} /></label><label>Confirm password<input name="confirmation" type="password" autoComplete="new-password" required minLength={8} maxLength={128} /></label><button className="button" type="submit">Update password</button></form>
  </section></div></main>;
}
