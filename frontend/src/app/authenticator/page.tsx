"use client";

import {
  GoogleAuthProvider,
  multiFactor,
  reauthenticateWithPopup,
  TotpMultiFactorGenerator,
  type TotpSecret,
} from "firebase/auth";
import Link from "next/link";
import { useState } from "react";
import { CodeForm } from "@/components/code-form";
import { useSession } from "@/lib/session";

export default function Authenticator() {
  const { auth } = useSession();
  const user = auth.currentUser!; // this page renders only for a signed-in user
  const [enrolled, setEnrolled] = useState(() =>
    multiFactor(user).enrolledFactors.some((f) => f.factorId === TotpMultiFactorGenerator.FACTOR_ID),
  );
  const [secret, setSecret] = useState<TotpSecret | null>(null);
  const [error, setError] = useState("");

  async function begin() {
    setError("");
    try {
      // Firebase enrols a factor only right after a sign-in.
      await reauthenticateWithPopup(user, new GoogleAuthProvider());
      const session = await multiFactor(user).getSession();
      setSecret(await TotpMultiFactorGenerator.generateSecret(session));
    } catch (e) {
      const { code, message } = e as { code?: string; message: string };
      setError(
        code === "auth/operation-not-allowed"
          ? "Authenticator codes are not switched on for this project."
          : message,
      );
    }
  }

  async function finish(code: string) {
    const assertion = TotpMultiFactorGenerator.assertionForEnrollment(secret!, code);
    await multiFactor(user).enroll(assertion, "Authenticator app");
    setEnrolled(true);
  }

  return (
    <main>
      <p>
        <Link href="/">← Cases</Link>
      </p>
      <h1>Authenticator app</h1>
      {enrolled ? (
        <p>Set up on this account. You are asked for a code each time you sign in.</p>
      ) : secret ? (
        <>
          <p>In your authenticator app, add an account and enter this setup key (time based):</p>
          <p>
            <code className="text">{secret.secretKey}</code>
          </p>
          <p>
            <a href={secret.generateQrCodeUrl(user.email ?? user.uid, "V-MAX")}>Open in an app on this device</a>
          </p>
          <CodeForm label="Code the app shows now" onCode={finish} />
        </>
      ) : (
        <>
          <p>Administrators, department heads and the commissioner need one before they get the role.</p>
          <button onClick={begin}>Set up</button>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </main>
  );
}
