import Link from "next/link";

export default function HomePage() {
  return <main className="shell">
    <header className="topbar"><Link className="brand" href="/">Job Alert</Link><nav className="nav" aria-label="Main navigation"><Link href="/login">Log in</Link><Link className="button" href="/signup">Create account</Link></nav></header>
    <section className="hero"><p className="eyebrow">A more focused job search</p><h1>Find work that fits the way you want to work.</h1>
      <p className="lead">Set up your search once. Keep relevant roles together, see why they fit, and track the ones you want to pursue.</p>
      <div className="actions"><Link className="button" href="/signup">Set up your search</Link><Link className="button secondary" href="/login">I already have an account</Link></div>
    </section>
  </main>;
}
