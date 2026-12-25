import Link from "next/link";
import { signUp } from "@/app/auth/actions";

export default async function SignupPage({ searchParams }: { searchParams: Promise<{ error?: string; notice?: string }> }) {
  const { error, notice } = await searchParams;
  return <main className="shell"><div className="auth-wrap"><Link className="brand" href="/">Job Alert</Link><section className="card" style={{ marginTop: 22 }}>
    <p className="eyebrow">Get started</p><h1>Create account</h1><p className="muted">Start with one search profile. Refine it whenever you need.</p>
    {error && <p className="error" role="alert">{error}</p>}{notice === "check-email" && <p className="success" role="status">Check your email to confirm your account, then log in.</p>}
    <form action={signUp} className="form"><label>Email<input name="email" type="email" autoComplete="email" required maxLength={254} /></label><label>Password<input name="password" type="password" autoComplete="new-password" required minLength={8} maxLength={128} /><span className="hint">Use at least 8 characters.</span></label><button className="button" type="submit">Create account</button></form>
    <p className="muted">Already registered? <Link href="/login">Log in</Link></p>
  </section></div></main>;
}
