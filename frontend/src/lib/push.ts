import { getApps } from "firebase/app";
import { signOut, type Auth } from "firebase/auth";
import { getMessaging, getToken, isSupported } from "firebase/messaging";
import { api } from "@/lib/api";
import { pushKey } from "@/lib/firebase";

const KEY = "vmax:push-token";

/** False where the browser cannot receive push, or the server has no key for it. */
export async function pushAvailable(): Promise<boolean> {
  return Boolean(pushKey()) && (await isSupported().catch(() => false));
}

export const pushIsOn = () => Boolean(localStorage.getItem(KEY)) && Notification.permission === "granted";

/** Must follow a click: the browser only asks for permission then. */
export async function turnOnPush(auth: Auth) {
  if ((await Notification.requestPermission()) !== "granted") {
    throw new Error("Notifications are blocked for this site in your browser settings.");
  }
  const serviceWorkerRegistration = await navigator.serviceWorker.register("/sw.js");
  const token = await getToken(getMessaging(getApps()[0]), { vapidKey: pushKey(), serviceWorkerRegistration });
  await api(auth, "/v1/devices", { method: "POST", body: JSON.stringify({ token }) });
  localStorage.setItem(KEY, token);
}

export async function turnOffPush(auth: Auth) {
  const token = localStorage.getItem(KEY);
  if (!token) return;
  await api(auth, "/v1/devices", { method: "DELETE", body: JSON.stringify({ token }) });
  localStorage.removeItem(KEY);
}

/** Sign out, first telling the server to stop pushing to this browser. */
export async function leave(auth: Auth) {
  // Never let an unreachable server keep someone signed in.
  await Promise.race([turnOffPush(auth).catch(() => {}), new Promise((done) => setTimeout(done, 3000))]);
  await signOut(auth);
}
