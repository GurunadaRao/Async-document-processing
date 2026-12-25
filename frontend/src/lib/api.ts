import type { Auth } from "firebase/auth";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly fields: Record<string, string> = {},
  ) {
    super(message);
  }
}

/** Calls the API as the signed-in user. */
export async function api<T>(auth: Auth, path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${await auth.currentUser?.getIdToken()}`);
  // For a file upload the browser must set the type itself, with the form's boundary.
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
    throw new ApiError(message, res.status, body?.error?.fields);
  }
  return body as T;
}
