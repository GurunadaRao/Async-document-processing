"use client";

import { GoogleAuthProvider, onIdTokenChanged, signInWithPopup, signOut, type Auth } from "firebase/auth";
import { useEffect, useState } from "react";
import { loadAuth } from "@/lib/firebase";

type Me = { email: string | null; role: string; department: string | null };

export default function Home() {
  const [auth, setAuth] = useState<Auth | null>(null);
  const [me, setMe] = useState<Me | null>(null);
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
          if (!user) return setMe(null);
          const res = await fetch("/v1/auth/me", {
            headers: { Authorization: `Bearer ${await user.getIdToken()}` },
          });
          if (res.ok) return setMe(await res.json());
          setMe(null);
          setError(`Sign-in was refused by the API (${res.status}).`);
        });
      })
      .catch((e: Error) => setError(e.message));
    return () => {
      cancelled = true;
      stop();
    };
  }, []);

  return (
    <main>
      <h1>V-MAX</h1>
      <p>Citizen grievance redressal</p>
      {error && <p role="alert">{error}</p>}
      {me ? (
        <>
          <p>
            {me.email} · {me.role}
            {me.department && ` · ${me.department}`}
          </p>
          <button onClick={() => auth && signOut(auth)}>Sign out</button>
        </>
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
