import { useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";
import type { Identity } from "../api/types";

export function LoginPage({ onLogin }: { onLogin: (identity: Identity) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      onLogin(await api<Identity>("POST", "/auth/login", { email, password }));
    } catch (error) {
      setMessage(error instanceof ApiError && error.status === 429
        ? "Too many attempts. Try again later."
        : error instanceof ApiError && error.status === 401
          ? "Invalid email or password."
          : "Could not sign in.");
    } finally {
      setPassword(""); // never keep the password around
      setBusy(false);
    }
  }

  return (
    <main className="login">
      <h1>BIKI security sandbox</h1>
      <form onSubmit={submit}>
        <label>Email<input name="email" type="email" autoComplete="username" value={email}
          onChange={(e) => setEmail(e.target.value)} required /></label>
        <label>Password<input name="password" type="password" autoComplete="current-password" value={password}
          onChange={(e) => setPassword(e.target.value)} required /></label>
        <button type="submit" disabled={busy}>Sign in</button>
        {message && <p className="problem" role="alert">{message}</p>}
      </form>
      <p className="muted">Local sandbox · synthetic accounts only</p>
    </main>
  );
}
