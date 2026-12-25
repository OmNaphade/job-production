import Link from "next/link";
import { signIn, signInWithGoogle } from "@/app/auth/actions";

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ error?: string }> }) {
  const { error } = await searchParams;
  return <main className="shell"><div className="auth-wrap"><Link className="brand" href="/">Job Alert</Link><section className="card" style={{ marginTop: 22 }}>
    <p className="eyebrow">Welcome back</p><h1>Log in</h1><p className="muted">Pick up where you left off.</p>
    {error && <p className="error" role="alert">{error === "confirmation-failed" ? "That email confirmation link is invalid or expired." : error}</p>}
    <form action={signIn} className="form"><label>Email<input name="email" type="email" autoComplete="email" required maxLength={254} /></label><label>Password<input name="password" type="password" autoComplete="current-password" required minLength={8} maxLength={128} /></label><button className="button" type="submit">Log in</button></form>
    <p className="muted"><Link href="/forgot-password">Forgot your password?</Link></p><form action={signInWithGoogle}><button className="button secondary" type="submit">Continue with Google</button></form>
    <p className="muted">New here? <Link href="/signup">Create an account</Link></p>
  </section></div></main>;
}
