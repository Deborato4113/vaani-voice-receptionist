"use client";

import { useState } from "react";

export default function LoginForm() {
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState(false);

  async function signIn(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    const r = await fetch("/api/login", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ password }),
    }).catch(() => null);
    if (r?.ok) {
      const next = new URLSearchParams(window.location.search).get("next");
      window.location.href = next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
      return;
    }
    const data = (await r?.json().catch(() => null)) as { error?: string } | null;
    setError(data?.error ?? "Couldn't reach the dashboard. Is it running?");
    setBusy(false);
  }

  return (
    <form onSubmit={signIn} className="login-form">
      <label htmlFor="pw">Password</label>
      <div className="pw">
        <input id="pw" type={show ? "text" : "password"} autoComplete="current-password" autoFocus value={password}
               onChange={(e) => setPassword(e.target.value)} aria-invalid={!!error} />
        <button type="button" onClick={() => setShow((v) => !v)} aria-pressed={show}
                aria-label={show ? "Hide password" : "Show password"}>
          {show ? "Hide" : "Show"}
        </button>
      </div>
      {error && <p className="login-error" role="alert">{error}</p>}
      <button className="btn primary" type="submit" disabled={busy || !password}>
        {busy ? "Signing in…" : "Sign in"}
      </button>
    </form>
  );
}
