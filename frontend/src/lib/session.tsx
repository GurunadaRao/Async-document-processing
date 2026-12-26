"use client";

import {
  getMultiFactorResolver,
  GoogleAuthProvider,
  onIdTokenChanged,
  signInWithPopup,
  TotpMultiFactorGenerator,
  type Auth,
  type MultiFactorError,
  type MultiFactorResolver,
} from "firebase/auth";
import Link from "next/link";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { CodeForm } from "@/components/code-form";
import { NotificationsLink } from "@/components/notifications-link";
import { api } from "@/lib/api";
import { loadAuth } from "@/lib/firebase";
import { leave } from "@/lib/push";
import { forgetActivity, useStaffSession } from "@/lib/staff-session";

type Me = { uid: string; email: string | null; role: string; department: string | null };
type Session = { auth: Auth; me: Me };

const SessionContext = createContext<Session | null>(null);

/** Only usable under SessionProvider, which renders its children for signed-in users only. */
export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession needs a SessionProvider");
  return session;
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [auth, setAuth] = useState<Auth | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [checking, setChecking] = useState(true);
  const [error, setError] = useState("");
  // Set while Google has accepted the account and the authenticator code is still needed.
  const [secondStep, setSecondStep] = useState<MultiFactorResolver | null>(null);

  useEffect(() => {
    let stop = () => {};
    let cancelled = false;
    loadAuth()
      .then((loaded) => {
        if (cancelled) return;
        setAuth(loaded);
        stop = onIdTokenChanged(loaded, async (user) => {
          setError("");
          if (!user) {
            setMe(null);
            return setChecking(false);
          }
          try {
            const body = await api<Me>(loaded, "/v1/auth/me");
            // A newer sign-in or sign-out may have happened while waiting.
            if (loaded.currentUser?.uid === user.uid) setMe(body);
          } catch (e) {
            if (loaded.currentUser?.uid !== user.uid) return;
            setMe(null);
            setError((e as Error).message);
          }
          setChecking(false);
        });
      })
      .catch((e: Error) => {
        setError(e.message);
        setChecking(false);
      });
    return () => {
      cancelled = true;
      stop();
    };
  }, []);

  useStaffSession(auth, me?.role);

  function signIn(loaded: Auth) {
    forgetActivity(); // a new sign-in starts a new idle period
    setError("");
    signInWithPopup(loaded, new GoogleAuthProvider()).catch((e: MultiFactorError) => {
      if (e.code !== "auth/multi-factor-auth-required") return setError(e.message);
      setSecondStep(getMultiFactorResolver(loaded, e));
    });
  }

  async function sendCode(resolver: MultiFactorResolver, code: string) {
    const factor = resolver.hints.find((h) => h.factorId === TotpMultiFactorGenerator.FACTOR_ID);
    if (!factor) throw new Error("This account has no authenticator app set up.");
    await resolver.resolveSignIn(TotpMultiFactorGenerator.assertionForSignIn(factor.uid, code));
    setSecondStep(null);
  }

  if (auth && me) {
    return (
      <SessionContext value={{ auth, me }}>
        <header>
          <Link href="/" className="brand">
            V-MAX
          </Link>
          <span className="who">
            {me.email} · {me.role}
            {me.department && ` · ${me.department}`}
          </span>
          <NotificationsLink auth={auth} />
          {me.role === "admin" && <Link href="/documents">Documents</Link>}
          <Link href="/authenticator">Authenticator app</Link>
          <button onClick={() => leave(auth)}>Sign out</button>
        </header>
        {/* A different user must not see what the previous one loaded. */}
        <div key={me.uid}>{children}</div>
      </SessionContext>
    );
  }
  return (
    <main>
      <h1>V-MAX</h1>
      <p>Citizen grievance redressal</p>
      {error && <p role="alert">{error}</p>}
      {checking ? (
        <p>Loading…</p>
      ) : secondStep ? (
        <>
          <CodeForm label="Code from your authenticator app" onCode={(code) => sendCode(secondStep, code)} />
          <p>
            <button onClick={() => setSecondStep(null)}>Cancel</button>
          </p>
        </>
      ) : (
        <button disabled={!auth} onClick={() => auth && signIn(auth)}>
          Sign in with Google
        </button>
      )}
    </main>
  );
}
