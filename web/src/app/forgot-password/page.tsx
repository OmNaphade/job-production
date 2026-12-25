import Link from "next/link";
import { requestPasswordReset } from "@/app/auth/actions";

export default async function ForgotPasswordPage({ searchParams }: { searchParams: Promise<{ error?: string; notice?: string }> }) {
  const { error, notice } = await searchParams;
  return <main className="shell"><div className="auth-wrap"><Link className="brand" href="/">Job Alert</Link><section className="card" style={{ marginTop: 22 }}>
    <p className="eyebrow">Account recovery</p><h1>Reset password</h1><p className="muted">Enter your email and we’ll send a reset link if an account matches.</p>
    {error && <p className="error" role="alert">{error}</p>}{notice === "sent" && <p className="success" role="status">If an account matches that email, a reset link is on its way.</p>}
    <form action={requestPasswordReset} className="form"><label>Email<input name="email" type="email" autoComplete="email" required maxLength={254} /></label><button className="button" type="submit">Send reset link</button></form>
    <p className="muted"><Link href="/login">Back to log in</Link></p>
  </section></div></main>;
}
