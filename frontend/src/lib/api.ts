import type { Auth } from "firebase/auth";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly fields: Record<string, string> = {},
    readonly code = "",
  ) {
    super(message);
  }
}

type Slot = { upload_id: string; url: string; headers: Record<string, string> };

/** Sends a file straight to storage, at an address the API signs for it. Returns the upload's id. */
export async function upload(auth: Auth, path: string, file: File, extra: object = {}): Promise<string> {
  const slot = await api<Slot>(auth, path, {
    method: "POST",
    body: JSON.stringify({ size_bytes: file.size, ...extra }),
  });
  // No sign-in token here: the address itself is the permission, and storage is another server.
  const sent = await fetch(slot.url, { method: "PUT", headers: slot.headers, body: file }).catch(() => null);
  if (!sent?.ok) throw new ApiError("The file could not be uploaded. Try again.", sent?.status ?? 0);
  return slot.upload_id;
}

/** Calls the API as the signed-in user. */
export async function api<T>(auth: Auth, path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${await auth.currentUser?.getIdToken()}`);
  if (typeof init.body === "string") headers.set("Content-Type", "application/json");
  let res: Response;
  try {
    res = await fetch(path, { ...init, headers });
  } catch {
    throw new ApiError("The API is not reachable.", 0);
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const message = body?.error?.message ?? `The request failed (${res.status}).`;
    throw new ApiError(message, res.status, body?.error?.fields, body?.error?.code);
  }
  return body as T;
}
