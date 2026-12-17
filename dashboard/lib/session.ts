/**
 * Dashboard sign-in: a signed cookie, no database.
 * The cookie holds an expiry time and an HMAC of it. The key comes from DASHBOARD_SECRET, or else
 * from the password itself, so changing the password signs everyone out.
 * Uses Web Crypto only, so it runs in the proxy as well as in route handlers.
 */

export const COOKIE = "vaani_session";
export const MAX_AGE = 7 * 24 * 3600; // a week

const enc = new TextEncoder();

function secret(): string | null {
  const pw = process.env.DASHBOARD_PASSWORD;
  if (!pw) return null;
  return process.env.DASHBOARD_SECRET || `vaani-session:${pw}`;
}

async function hmac(data: string, key: string): Promise<string> {
  const k = await crypto.subtle.importKey("raw", enc.encode(key), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = new Uint8Array(await crypto.subtle.sign("HMAC", k, enc.encode(data)));
  return Array.from(sig, (b) => b.toString(16).padStart(2, "0")).join("");
}

/** Same length strings compared without stopping at the first difference. */
export function sameText(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

export function passwordSet(): boolean {
  return !!process.env.DASHBOARD_PASSWORD;
}

export async function makeSession(now = Date.now()): Promise<string> {
  const key = secret();
  if (!key) throw new Error("DASHBOARD_PASSWORD is not set");
  const expires = String(Math.floor(now / 1000) + MAX_AGE);
  return `${expires}.${await hmac(expires, key)}`;
}

export async function validSession(value: string | undefined, now = Date.now()): Promise<boolean> {
  const key = secret();
  if (!key || !value) return false;
  const [expires, sig] = value.split(".");
  if (!expires || !sig || Number(expires) * 1000 < now) return false;
  return sameText(sig, await hmac(expires, key));
}

/** Password check that takes the same time whether the first letter or the last one is wrong. */
export async function passwordMatches(given: string): Promise<boolean> {
  const pw = process.env.DASHBOARD_PASSWORD;
  if (!pw) return false;
  const [a, b] = await Promise.all([hmac(given, "vaani-pw"), hmac(pw, "vaani-pw")]);
  return sameText(a, b);
}
