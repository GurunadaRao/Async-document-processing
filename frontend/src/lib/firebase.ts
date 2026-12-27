import { getApps, initializeApp } from "firebase/app";
import { connectAuthEmulator, getAuth, type Auth } from "firebase/auth";

let vapid = "";
/** The server's public key for web push; empty until it is configured. */
export const pushKey = () => vapid;

export async function loadAuth(): Promise<Auth> {
  const res = await fetch("/v1/auth/config");
  if (!res.ok) throw new Error("The API is not reachable.");
  const { authEmulatorUrl, ...config } = await res.json();
  if (!config.apiKey) throw new Error("Firebase is not configured on the server.");
  vapid = config.vapidKey;
  if (getApps().length) return getAuth(getApps()[0]);
  const auth = getAuth(initializeApp(config));
  // Set by the API only for a local demo- project (docs/design.md section 6).
  if (authEmulatorUrl) connectAuthEmulator(auth, authEmulatorUrl, { disableWarnings: true });
  return auth;
}
