import { NextRequest } from "next/server";
import { upstream, current, fixtures } from "../../../lib/server";
async function forward(req: NextRequest) {
  const path = req.nextUrl.pathname.slice(4);
  if (
    !/^\/(auth|admin|adapters|clients|health)(\/|$)/.test(path) ||
    /%2f|%5c|%2e|\\/i.test(path)
  )
    return Response.json({}, { status: 404 });
  const origin = req.headers.get("origin");
  if (
    req.method !== "GET" &&
    (!origin ||
      origin !==
        (process.env.APP_ORIGIN || "http://" + req.headers.get("host")))
  )
    return Response.json({}, { status: 403 });
  const headers = new Headers();
  for (const key of ["content-type", "cookie", "origin", "x-csrf-token"]) {
    const value = req.headers.get(key);
    if (value) headers.set(key, value);
  }
  try {
    // Stage 0 has no auth dependency. Never pass private requests through an unprotected upstream.
    if (!fixtures && !path.startsWith("/auth/") && path !== "/health") {
      const user = await current();
      if (!user) return Response.json({}, { status: 401 });
      if (user.mustChangePassword) return Response.json({}, { status: 403 });
    }
    const res = await fetch(upstream + path + req.nextUrl.search, {
      method: req.method,
      headers,
      redirect: "error",
      cache: "no-store",
      signal: AbortSignal.timeout(65000),
      body: req.method === "GET" ? undefined : await req.text(),
    });
    const out = new Headers({
      "content-type": "application/json",
      "cache-control": "no-store",
    });
    for (const cookie of res.headers.getSetCookie())
      out.append("set-cookie", cookie);
    return new Response(res.body, { status: res.status, headers: out });
  } catch {
    return Response.json({ error: { code: "UNAVAILABLE" } }, { status: 503 });
  }
}
export { forward as GET, forward as POST, forward as PATCH, forward as PUT };
