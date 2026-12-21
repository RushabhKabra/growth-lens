"use client";
import { Suspense, useState, type FormEvent } from "react";
import { useSearchParams } from "next/navigation";

/** Sign-in page for GL_AUTH=accounts. The API sets an HttpOnly session cookie; the page never sees it. */
function LoginForm() {
  const params = useSearchParams();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    const r = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ username: form.get("username"), password: form.get("password") }),
    });
    setBusy(false);
    if (!r.ok) {
      setError((await r.json().catch(() => ({}))).detail ?? "Sign-in failed");
      return;
    }
    const next = params.get("next") ?? "/";
    window.location.assign(next.startsWith("/") && !next.startsWith("//") ? next : "/");   // stay on this site
  }

  return (
    <form onSubmit={submit} className="card" style={{ maxWidth: 380 }} data-testid="login-form">
      <h1 style={{ marginTop: 0 }}>Sign in</h1>
      <label htmlFor="username">User name</label>
      <input id="username" name="username" type="text" autoComplete="username" required autoFocus />
      <label htmlFor="password" style={{ marginTop: 12 }}>Password</label>
      <input id="password" name="password" type="password" autoComplete="current-password" required />
      {error && <p className="neg" role="alert">{error}</p>}
      <button type="submit" disabled={busy} style={{ marginTop: 16 }}>{busy ? "Signing in…" : "Sign in"}</button>
      <p className="small muted">Accounts are set up by an admin with <code>python -m growthlens.auth</code>.</p>
    </form>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}
