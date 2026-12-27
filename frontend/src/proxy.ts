import { NextResponse, type NextRequest } from "next/server";

// Where the browser uploads files to and reads photos from: the storage endpoint's origin.
const STORAGE = process.env.STORAGE_ORIGIN ?? "http://127.0.0.1:9000";
// Only for local work against the Auth emulator; `next dev` allows its usual address.
const EMULATOR =
  process.env.AUTH_EMULATOR_ORIGIN ?? (process.env.NODE_ENV === "development" ? "http://127.0.0.1:9099" : "");

/** A script runs only if it carries this request's nonce, or was loaded by one that does. */
export function proxy(request: NextRequest) {
  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const dev = process.env.NODE_ENV === "development";
  const policy = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    `style-src 'self' ${dev ? "'unsafe-inline'" : `'nonce-${nonce}'`}`,
    `img-src 'self' data: ${STORAGE}`,
    `connect-src 'self' https://*.googleapis.com ${STORAGE} ${EMULATOR}`,
    // Google sign-in runs a helper frame from the project's auth domain.
    `frame-src https://*.firebaseapp.com https://*.web.app https://apis.google.com ${EMULATOR}`,
    "worker-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");

  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", policy); // Next reads the nonce from here
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  return response;
}

export const config = {
  // Pages only: not the API rewrite, static files or the service worker.
  matcher: ["/((?!v1|_next/static|_next/image|favicon.ico|sw.js).*)"],
};
