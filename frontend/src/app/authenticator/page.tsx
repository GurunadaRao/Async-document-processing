"use client";

import { GoogleAuthProvider, reauthenticateWithPopup } from "firebase/auth";
import { ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { CodeForm } from "@/components/code-form";
import { PageHeader } from "@/components/ui/page";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";

type Setup = { secret: string; uri: string };

export default function Authenticator() {
  const { auth } = useSession();
  const user = auth.currentUser!; // this page renders only for a signed-in user
  const [enrolled, setEnrolled] = useState<boolean | null>(null);
  const [secret, setSecret] = useState<Setup | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ enrolled: boolean }>(auth, "/v1/auth/totp")
      .then((found) => setEnrolled(found.enrolled))
      .catch((e: Error) => setError(e.message));
  }, [auth]);

  async function begin() {
    setError("");
    try {
      // The API sets up an app only right after a sign-in.
      await reauthenticateWithPopup(user, new GoogleAuthProvider());
      setSecret(await api<Setup>(auth, "/v1/auth/totp/setup", { method: "POST" }));
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function finish(code: string) {
    await api(auth, "/v1/auth/totp/verify", { method: "POST", body: JSON.stringify({ code }) });
    setEnrolled(true);
  }

  return (
    <main className="!max-w-xl">
      <PageHeader title="Authenticator app" />
      <div className="card">
      {enrolled ? (
        <p className="flex items-start gap-3">
          <ShieldCheck className="mt-0.5 h-5 w-5 flex-shrink-0 text-success" />
          Set up on this account. Staff who need it are asked for a code each time they sign in.
        </p>
      ) : secret ? (
        <>
          <p>
            <strong>1.</strong> In your authenticator app, add an account and enter this setup key (time based):
          </p>
          <p>
            <code className="text block rounded-lg bg-sunken px-3 py-2 font-mono text-base">{secret.secret}</code>
          </p>
          <p>
            <a href={secret.uri}>Open in an app on this device</a>
          </p>
          <p>
            <strong>2.</strong> Type the code the app shows to finish.
          </p>
          <CodeForm label="Code the app shows now" onCode={finish} />
        </>
      ) : enrolled === false ? (
        <>
          <p>Administrators, department heads and the commissioner need one before they get the role.</p>
          <button onClick={begin}>Set up</button>
        </>
      ) : (
        !error && <p role="status">Loading…</p>
      )}
      {error && <p role="alert">{error}</p>}
      </div>
    </main>
  );
}
