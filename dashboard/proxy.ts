import { NextResponse, type NextRequest } from "next/server";
import { COOKIE, validSession } from "@/lib/session";

/**
 * Every dashboard page needs a sign-in: it shows patients' names and phone numbers.
 * Left open: the sign-in itself, and the "Call us" widget (/embed, /embed.js) that goes on a public website.
 */
const OPEN = [/^\/login$/, /^\/api\/login$/, /^\/embed(\/|$)/, /^\/embed\.js$/, /^\/embed-demo\.html$/, /^\/fonts\//];

export async function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (OPEN.some((r) => r.test(pathname))) return NextResponse.next();
  if (await validSession(request.cookies.get(COOKIE)?.value)) return NextResponse.next();
  if (pathname.startsWith("/api/")) return NextResponse.json({ error: "Sign in first" }, { status: 401 });
  const login = new URL("/login", request.url);
  if (pathname !== "/") login.searchParams.set("next", pathname + search);
  return NextResponse.redirect(login);
}

export const config = {
  // Not Next's own files and images.
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
