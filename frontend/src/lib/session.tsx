"use client";

import {
  GoogleAuthProvider,
  onIdTokenChanged,
  signInWithEmailAndPassword,
  signInWithPopup,
  type Auth,
} from "firebase/auth";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { AppShell } from "@/components/app-shell";
import { CodeForm } from "@/components/code-form";
import { GoogleButton, LoginScreen, PasswordForm } from "@/components/login-screen";
import { api, ApiError } from "@/lib/api";
import { loadAuth } from "@/lib/firebase";
import { leave } from "@/lib/push";
import type { Me } from "@/lib/sections";
import { forgetActivity, useStaffSession } from "@/lib/staff-session";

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
  const [needsCode, setNeedsCode] = useState(false);

  useEffect(() => {
    let stop = () => {};
    let cancelled = false;
    loadAuth()
      .then((loaded) => {
        if (cancelled) return;
        setAuth(loaded);
        stop = onIdTokenChanged(loaded, async (user) => {
          setError("");
          setNeedsCode(false);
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
            if ((e as ApiError).code === "second_factor_required") setNeedsCode(true);
            else setError((e as Error).message);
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
    signInWithPopup(loaded, new GoogleAuthProvider()).catch((e: Error) => setError(e.message));
  }

  async function signInWithPassword(loaded: Auth, email: string, password: string) {
    forgetActivity();
    setError("");
    try {
      await signInWithEmailAndPassword(loaded, email, password);
    } catch (e) {
      // One answer for a wrong address and a wrong password, so neither can be probed.
      const off = (e as { code?: string }).code === "auth/operation-not-allowed";
      setError(off ? "Email sign-in is not switched on." : "Wrong email or password, or try again shortly.");
    }
  }

  async function sendCode(loaded: Auth, code: string) {
    await api(loaded, "/v1/auth/totp/verify", { method: "POST", body: JSON.stringify({ code }) });
    setMe(await api<Me>(loaded, "/v1/auth/me"));
    setNeedsCode(false);
  }

  if (auth && me) {
    return (
      <SessionContext value={{ auth, me }}>
        {/* A different user must not see what the previous one loaded. */}
        <AppShell key={me.uid} auth={auth} me={me}>
          {children}
        </AppShell>
      </SessionContext>
    );
  }
  const code = needsCode && auth;
  return (
    <LoginScreen
      title={code ? "Enter your code" : "Sign in"}
      about={code ? "One more step for staff accounts." : "Use your Google account, or an email and password."}
    >
      {error && <p role="alert">{error}</p>}
      {checking ? (
        <p role="status" className="text-muted">Loading…</p>
      ) : code ? (
        <>
          <CodeForm label="Code from your authenticator app" onCode={(value) => sendCode(auth, value)} />
          <p>
            <button onClick={() => leave(auth)}>Cancel</button>
          </p>
        </>
      ) : (
        <>
          <GoogleButton disabled={!auth} onClick={() => auth && signIn(auth)} />
          <p className="!my-4 text-center text-muted">or</p>
          <PasswordForm
            disabled={!auth}
            onSubmit={(email, password) => auth && signInWithPassword(auth, email, password)}
          />
        </>
      )}
    </LoginScreen>
  );
}
