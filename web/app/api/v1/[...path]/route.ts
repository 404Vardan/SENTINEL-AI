// Server-side proxy (BFF) to the SENTINEL engine.
//  * The engine token lives only in this server process (SENTINEL_API_TOKEN, never NEXT_PUBLIC_*): the browser never sees it.
//  * Each browser gets an anonymous, httpOnly session id; the engine scopes reports/runbooks to it.
//  * Only known engine routes are forwarded, with a body-size cap, an Origin check on writes and a timeout.
import { randomBytes } from "node:crypto";
import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

const ENGINE = (process.env.SENTINEL_API_URL || "http://localhost:8000").replace(/\/$/, "");
const TOKEN = process.env.SENTINEL_API_TOKEN || "";
const TRUST_PROXY = process.env.SENTINEL_TRUST_PROXY === "1";
const MAX_BODY = (Number(process.env.SENTINEL_MAX_UPLOAD_MB) || 20) * 1024 * 1024 + 1024 * 1024; // engine cap + multipart framing
const COOKIE = "sentinel_sid";

const ALLOWED: [string, RegExp][] = [
  ["GET", /^health$/],
  ["GET", /^schema$/],
  ["GET", /^samples$/],
  ["POST", /^samples\/[A-Za-z0-9_-]{1,64}\/triage$/],
  ["GET", /^reports$/],
  ["GET", /^reports\/[0-9a-f]{32}(\/sources|\/similar)?$/],
  ["POST", /^reports\/[0-9a-f]{32}\/feedback$/],
  ["DELETE", /^reports\/[0-9a-f]{32}$/],
  ["POST", /^triage$/],
  ["POST", /^triage\/json$/],
  ["GET", /^runbooks$/],
  ["GET", /^runbooks\/[A-Za-z0-9._-]{1,120}$/],
  ["POST", /^runbooks$/],
  ["DELETE", /^runbooks\/[A-Za-z0-9._-]{1,120}$/],
  ["POST", /^scan$/],
];

const json = (status: number, detail: string) => NextResponse.json({ detail }, { status });

async function handle(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const rel = path.join("/");
  const method = req.method;
  if (path.some((p) => p === "" || p === "." || p === ".." || p.includes("\\")) || !ALLOWED.some(([m, re]) => m === method && re.test(rel))) {
    return json(404, "not found");
  }

  if (method !== "GET") {
    // CSRF defence in depth (the cookie is also SameSite=Strict): writes must come from this site.
    const origin = req.headers.get("origin");
    if (origin) {
      // Compare with the host the browser actually addressed (behind a trusted proxy: the forwarded host).
      const host = (TRUST_PROXY && req.headers.get("x-forwarded-host")) || req.headers.get("host") || "";
      let originHost = "";
      try {
        originHost = new URL(origin).host;
      } catch {
        /* "null" or malformed origin */
      }
      if (!originHost || originHost !== host) return json(403, "cross-origin request refused");
    }
    const len = Number(req.headers.get("content-length") ?? "0");
    if (len > MAX_BODY) return json(413, "request body too large");
  }

  let sid = req.cookies.get(COOKIE)?.value ?? "";
  const fresh = !/^[A-Za-z0-9_-]{16,64}$/.test(sid);
  if (fresh) sid = randomBytes(24).toString("base64url");

  const headers = new Headers({ "X-Sentinel-Session": sid });
  if (TOKEN) headers.set("X-API-Key", TOKEN);
  const ct = req.headers.get("content-type");
  if (ct) headers.set("Content-Type", ct);
  if (TRUST_PROXY) {
    const ip = (req.headers.get("x-forwarded-for") ?? "").split(",")[0].trim() || req.headers.get("x-real-ip") || "";
    if (ip) headers.set("X-Sentinel-Client-IP", ip);
  }

  let body: ArrayBuffer | undefined;
  if (method === "POST") {
    body = await req.arrayBuffer();
    if (body.byteLength > MAX_BODY) return json(413, "request body too large");
  }

  let upstream: Response;
  try {
    upstream = await fetch(`${ENGINE}/api/v1/${rel}${req.nextUrl.search}`, {
      method,
      headers,
      body,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(120_000),
    });
  } catch {
    return json(502, "engine unavailable");
  }

  const out = new NextResponse(upstream.body, { status: upstream.status });
  const type = upstream.headers.get("content-type");
  if (type) out.headers.set("Content-Type", type);
  const retry = upstream.headers.get("retry-after");
  if (retry) out.headers.set("Retry-After", retry);
  out.headers.set("Cache-Control", "no-store");
  if (fresh) {
    out.cookies.set(COOKIE, sid, {
      httpOnly: true,
      sameSite: "strict",
      secure: req.nextUrl.protocol === "https:" || req.headers.get("x-forwarded-proto") === "https",
      path: "/",
      maxAge: 60 * 60 * 24 * 30,
    });
  }
  return out;
}

export { handle as GET, handle as POST, handle as DELETE };
