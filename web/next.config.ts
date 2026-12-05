import type { NextConfig } from "next";

// The browser always calls same-origin /api/v1/*; Next proxies to the engine.
// SENTINEL_API_URL is read at build time (Docker passes http://api:8000).
const apiUrl = process.env.SENTINEL_API_URL || "http://localhost:8000";

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return [
      { source: "/api/v1/:path*", destination: `${apiUrl}/api/v1/:path*` },
      { source: "/api-docs", destination: `${apiUrl}/docs` },
      { source: "/openapi.json", destination: `${apiUrl}/openapi.json` },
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
        ],
      },
    ];
  },
};

export default nextConfig;
