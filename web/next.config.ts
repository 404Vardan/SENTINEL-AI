import type { NextConfig } from "next";

// The browser calls same-origin /api/v1/*, served by app/api/v1/[...path]/route.ts (a server-side proxy that holds
// the engine token). Only the optional interactive docs are rewritten; the engine disables them in production.
const apiUrl = process.env.SENTINEL_API_URL || "http://localhost:8000";
const dev = process.env.NODE_ENV !== "production";

// Enforced CSP. 'unsafe-inline' for scripts/styles is required by Next's inline bootstrap + the film's inline styles;
// everything else (frames, objects, base-uri, form targets, third-party origins) is locked down.
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${dev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  `connect-src 'self'${dev ? " ws: http://localhost:*" : ""}`,
  "worker-src 'self' blob:",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return [
      ...(dev
        ? [
            { source: "/api-docs", destination: `${apiUrl}/docs` },
            { source: "/openapi.json", destination: `${apiUrl}/openapi.json` },
          ]
        : []),
    ];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "Content-Security-Policy", value: csp },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
          { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
          { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" },
        ],
      },
    ];
  },
};

export default nextConfig;
