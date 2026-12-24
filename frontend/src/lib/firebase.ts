import { getApps, initializeApp } from "firebase/app";
import { getAuth, type Auth } from "firebase/auth";

export async function loadAuth(): Promise<Auth> {
  const res = await fetch("/v1/auth/config");
  if (!res.ok) throw new Error("The API is not reachable.");
  const config = await res.json();
  if (!config.apiKey) throw new Error("Firebase is not configured on the server.");
  return getAuth(getApps()[0] ?? initializeApp(config));
}
