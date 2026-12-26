import { NextResponse, type NextRequest } from "next/server";

/**
 * Optional protection for a shared deploy (Council 3, engineer). Off when the env vars are empty,
 * which is the local `make dev` case.
 *  - GL_AUTH=accounts               per-person accounts and roles; pages need a session cookie.
 *  - GL_BASIC_AUTH="user:password"  one shared browser sign-in for the whole site (simpler, older).
 *  - GL_API_KEY                     added here to /api/* requests on their way to FastAPI, so the
 *                                   key stays on the server and never reaches the page.
 *  - GL_CLIENT_IP_HEADER            the header in which this host gives the visitor's real address.
 */
const OPEN = new Set(["/login", "/api/auth/login", "/api/auth/logout", "/api/auth/me", "/api/health", "/api/ready",
  "/api/auth/sso/start", "/api/auth/sso/callback"]);

export function middleware(req: NextRequest) {
  // GL_AUTH=accounts: per-person sign-in (growthlens/auth.py). The API checks the session cookie
  // and the role on every call; here we only send a browser with no session to the sign-in page.
  if (process.env.GL_AUTH === "accounts" && !OPEN.has(req.nextUrl.pathname) && !req.cookies.get("gl_session")) {
    if (req.nextUrl.pathname.startsWith("/api/")) {
      return NextResponse.json({ detail: "Sign in required" }, { status: 401 });
    }
    const url = req.nextUrl.clone();
    url.pathname = "/login";
    url.search = `?next=${encodeURIComponent(req.nextUrl.pathname + req.nextUrl.search)}`;
    return NextResponse.redirect(url);
  }
  const basic = process.env.GL_BASIC_AUTH ?? "";
  let user = "";
  if (basic) {
    const header = req.headers.get("authorization") ?? "";
    const given = header.startsWith("Basic ") ? atob(header.slice(6)) : "";
    if (!timingSafeEqual(given, basic)) {
      return new NextResponse("Sign in required", { status: 401, headers: { "WWW-Authenticate": 'Basic realm="Growth Lens"' } });
    }
    user = given.split(":")[0];
  }
  if (req.nextUrl.pathname.startsWith("/api/")) {
    const headers = new Headers(req.headers);
    headers.delete("x-gl-client");
    const visitor = visitorAddress(req);
    if (visitor) headers.set("x-gl-client", visitor);   // failed sign-ins are counted per visitor
    headers.delete("x-gl-user");                       // never trust a user name sent by the browser
    if (process.env.GL_API_KEY) headers.set("x-api-key", process.env.GL_API_KEY);
    if (user) headers.set("x-gl-user", user);
    return NextResponse.next({ request: { headers } });
  }
  return NextResponse.next();
}

/**
 * A visitor can send any x-forwarded-for they like, and hosts add to it rather than replace it, so its first entry
 * can be made up. With GL_CLIENT_IP_HEADER set, only that header counts: if it is missing, the address is left out and
 * the API counts everyone together, which is stricter.
 */
function visitorAddress(req: NextRequest): string {
  const trusted = process.env.GL_CLIENT_IP_HEADER;
  if (trusted) return (req.headers.get(trusted) ?? "").trim();
  return (req.headers.get("x-forwarded-for") ?? "").split(",").pop()!.trim();   // the last entry is the nearest proxy's
}

function timingSafeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export const config = { matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"] };
