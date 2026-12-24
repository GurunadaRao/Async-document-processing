"use client";

import { GoogleAuthProvider, onIdTokenChanged, signInWithPopup, signOut, type Auth } from "firebase/auth";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { loadAuth } from "@/lib/firebase";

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

  if (auth && me) {
    return (
      <SessionContext value={{ auth, me }}>
        <header>
          <span>
            {me.email} · {me.role}
            {me.department && ` · ${me.department}`}
          </span>
          <button onClick={() => signOut(auth)}>Sign out</button>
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
      ) : (
        <button
          disabled={!auth}
          onClick={() =>
            auth && signInWithPopup(auth, new GoogleAuthProvider()).catch((e: Error) => setError(e.message))
          }
        >
          Sign in with Google
        </button>
      )}
    </main>
  );
}
