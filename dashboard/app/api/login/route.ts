import { NextResponse, type NextRequest } from "next/server";
import { COOKIE, MAX_AGE, makeSession, passwordMatches, passwordSet } from "@/lib/session";

// Wrong guesses per address in the last 10 minutes; after 5, wait.
const tries = new Map<string, number[]>();

function address(request: NextRequest): string {
  return request.headers.get("x-forwarded-for")?.split(",")[0].trim() || "local";
}

export async function POST(request: NextRequest) {
  if (!passwordSet()) {
    return NextResponse.json({ error: "No password set. Add DASHBOARD_PASSWORD to dashboard/.env.local and restart." }, { status: 503 });
  }
  const who = address(request);
  const now = Date.now();
  const recent = (tries.get(who) ?? []).filter((t) => now - t < 10 * 60_000);
  if (recent.length >= 5) {
    return NextResponse.json({ error: "Too many wrong tries. Wait 10 minutes and try again." }, { status: 429 });
  }
  const { password } = (await request.json().catch(() => ({}))) as { password?: string };
  if (!password || !(await passwordMatches(password))) {
    tries.set(who, [...recent, now]);
    await new Promise((r) => setTimeout(r, 600)); // slows down guessing
    return NextResponse.json({ error: "That password isn't right." }, { status: 401 });
  }
  tries.delete(who);
  const res = NextResponse.json({ ok: true });
  res.cookies.set(COOKIE, await makeSession(), {
    httpOnly: true, // page scripts can't read it
    sameSite: "lax",
    secure: request.nextUrl.protocol === "https:",
    path: "/",
    maxAge: MAX_AGE,
  });
  return res;
}
