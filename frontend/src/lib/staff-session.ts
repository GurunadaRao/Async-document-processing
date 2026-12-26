import { browserSessionPersistence, indexedDBLocalPersistence, setPersistence, type Auth } from "firebase/auth";
import { useEffect } from "react";
import { leave } from "@/lib/push";

const IDLE_MS = 30 * 60 * 1000;
const KEY = "vmax:last-active";

export const forgetActivity = () => sessionStorage.removeItem(KEY);

/**
 * Staff are signed out when the browser closes or after 30 minutes without activity
 * (docs/spec.md section 9). A browser control: the API does not enforce it.
 */
export function useStaffSession(auth: Auth | null, role: string | undefined) {
  useEffect(() => {
    if (!auth || !role) return;
    if (role === "citizen") {
      setPersistence(auth, indexedDBLocalPersistence);
      return;
    }
    setPersistence(auth, browserSessionPersistence);

    // The time is stored, not counted down, so sleep and reloads cannot stretch it.
    const expired = () => Date.now() - Number(sessionStorage.getItem(KEY) ?? Date.now()) >= IDLE_MS;
    const check = () => {
      if (!expired()) return;
      forgetActivity();
      leave(auth);
    };
    const touch = () => {
      if (expired()) return check();
      sessionStorage.setItem(KEY, String(Date.now()));
    };
    touch();
    const events = ["pointerdown", "keydown", "scroll"] as const;
    events.forEach((name) => window.addEventListener(name, touch, { passive: true }));
    document.addEventListener("visibilitychange", check);
    const timer = setInterval(check, 15_000);
    return () => {
      events.forEach((name) => window.removeEventListener(name, touch));
      document.removeEventListener("visibilitychange", check);
      clearInterval(timer);
    };
  }, [auth, role]);
}
