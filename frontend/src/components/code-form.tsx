"use client";

import { useState, type FormEvent } from "react";

/** A six-digit authenticator code. Shows why it was refused. */
export function CodeForm({ label, onCode }: { label: string; onCode: (code: string) => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = String(new FormData(event.currentTarget).get("code"));
    setBusy(true);
    setError("");
    try {
      await onCode(code);
    } catch (e) {
      const { code: reason, message } = e as { code?: string; message: string };
      setError(reason === "auth/invalid-verification-code" ? "That code was not accepted." : message);
    }
    setBusy(false);
  }

  return (
    <form onSubmit={submit}>
      <label>
        {label}
        <input name="code" required inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code" />
      </label>
      {error && <p role="alert">{error}</p>}
      <button disabled={busy}>Confirm</button>
    </form>
  );
}
