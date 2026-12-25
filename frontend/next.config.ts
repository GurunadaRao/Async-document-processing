import type { NextConfig } from "next";

const apiUrl = process.env.API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  // Next buffers a rewritten request body up to 10 MB and silently drops the rest. An upload of
  // a 10 MB file is a little larger than that with its form headers.
  experimental: { proxyClientMaxBodySize: "11mb" },
  // The browser talks to one origin, so the API needs no CORS.
  async rewrites() {
    return [{ source: "/v1/:path*", destination: `${apiUrl}/v1/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          // Partial policy. Add script-src with nonces before release.
          {
            key: "Content-Security-Policy",
            value: "object-src 'none'; base-uri 'self'; frame-ancestors 'none'",
          },
          { key: "X-Content-Type-Options", value: "nosniff" },
        ],
      },
    ];
  },
};

export default nextConfig;
