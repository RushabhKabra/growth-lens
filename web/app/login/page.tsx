"use client";
import { Suspense, useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "next/navigation";
import { call } from "@/lib/api";

/** Sign-in page for GL_AUTH=accounts. The API sets an HttpOnly session cookie; the page never sees it. */
function LoginForm() {
  const params = useSearchParams();
  const [error, setError] = useState<string | null>(params.get("error"));
  const [busy, setBusy] = useState(false);
  const [sso, setSso] = useState<{ label: string } | null>(null);
  useEffect(() => {
    fetch("/api/auth/me", { cache: "no-store" }).then((r) => r.json()).then((m) => setSso(m.sso ?? null)).catch(() => {});
  }, []);
  const next = params.get("next") ?? "/";

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    const r = await call("/api/auth/login", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ username: form.get("username"), password: form.get("password") }),
    }).catch(() => null);
    setBusy(false);
    if (!r) {
      setError("The server didn't answer. Try again in a moment.");
      return;
    }
    if (!r.ok) {
      setError((await r.json().catch(() => ({}))).detail ?? "Sign-in failed");
      return;
    }
    window.location.assign(next.startsWith("/") && !next.startsWith("//") ? next : "/");   // stay on this site
  }

  return (
    <form onSubmit={submit} className="card" style={{ maxWidth: 380 }} data-testid="login-form">
      <h1 style={{ marginTop: 0 }}>Sign in</h1>
      {sso && (
        <>
          <a className="btn" href={`/api/auth/sso/start?next=${encodeURIComponent(next)}`} data-testid="sso-button"
             style={{ display: "block", textAlign: "center", marginBottom: 16 }}>
            Sign in with {sso.label}
          </a>
          <p className="small muted" style={{ textAlign: "center" }}>or with a Growth Lens password</p>
        </>
      )}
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
