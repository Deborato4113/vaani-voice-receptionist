// Reads the voice bot's files from disk. Nothing here writes anything.
//
// VAANI_DIR points at the voice-receptionist folder (default: the folder above
// this dashboard). Files used:
//   business.json            clinic name, timezone, services
//   logs/bookings.json       bookings (local calendar mode)
//   logs/calls/*.json        one file per call: transcript + engine events
//   logs/latency.jsonl       response delay per turn
//   logs/messages.log        SMS / WhatsApp messages sent

import fs from "node:fs";
import path from "node:path";

export const ROOT = process.env.VAANI_DIR
  ? path.resolve(process.env.VAANI_DIR)
  : path.resolve(process.cwd(), "..");

const LOGS = path.join(ROOT, "logs");

export type Booking = {
  booking_id: string;
  name: string;
  phone: string;
  service: string;
  start: string;
  end: string;
};

export type ChatMessage = {
  role: string;
  content?: unknown;
  tool_calls?: { id?: string; function: { name: string; arguments: string } }[];
  tool_call_id?: string;
};

export type EngineEvent = { kind: string; [key: string]: unknown };

export type Outcome = "booked" | "rescheduled" | "cancelled" | "transferred" | "error" | "no booking" | "info only";

export type CallLog = {
  id: string;
  startedAt: Date | null;
  messages: ChatMessage[];
  events: EngineEvent[];
  outcome: Outcome;
  callerTurns: number;
  firstWords: string;
};

export type Business = {
  name: string;
  agent_name?: string;
  timezone: string;
  address?: string;
  services: Record<string, { minutes: number; price: string }>;
  hours?: Record<string, [string, string][]>;
  holidays?: Record<string, string>;
  special_hours?: Record<string, [string, string][]>;
};

function readJson<T>(file: string, fallback: T): T {
  try {
    return JSON.parse(fs.readFileSync(file, "utf-8")) as T;
  } catch {
    return fallback;
  }
}

function readLines(file: string): string[] {
  try {
    return fs.readFileSync(file, "utf-8").split(/\r?\n/).filter(Boolean);
  } catch {
    return [];
  }
}

export function business(): Business {
  return readJson<Business>(path.join(ROOT, "business.json"), {
    name: "Clinic",
    agent_name: "the receptionist",
    timezone: "Asia/Kolkata",
    services: {},
  });
}

export function textOf(content: unknown): string {
  if (typeof content === "string") return content;
  if (Array.isArray(content)) {
    return content
      .map((part) => (part && typeof part === "object" && "text" in part ? String((part as { text: unknown }).text) : ""))
      .join(" ");
  }
  return "";
}

// Call ids look like 20261213-173513-2910b5 (local time of the bot).
function parseCallId(id: string): Date | null {
  const m = id.match(/^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})(\d{2})/);
  if (!m) return null;
  const [, y, mo, d, h, mi, s] = m;
  return new Date(`${y}-${mo}-${d}T${h}:${mi}:${s}+05:30`);
}

function outcomeOf(events: EngineEvent[], messages: ChatMessage[]): Outcome {
  const kinds = new Set(events.map((e) => e.kind));
  if (kinds.has("tool_error")) return "error";
  if (events.some((e) => e.kind === "booked" && e.replaced)) return "rescheduled";
  if (kinds.has("booked")) return "booked";
  if (kinds.has("cancelled")) return "cancelled";
  if (kinds.has("handover")) return "transferred";
  const usedInfo = messages.some((m) => m.tool_calls?.some((t) => t.function.name === "business_info"));
  return usedInfo ? "info only" : "no booking";
}

export function calls(): CallLog[] {
  const dir = path.join(LOGS, "calls");
  let files: string[] = [];
  try {
    files = fs.readdirSync(dir).filter((f) => f.endsWith(".json"));
  } catch {
    return [];
  }
  return files
    .map((f) => {
      const id = f.replace(/\.json$/, "");
      const data = readJson<{ messages?: ChatMessage[]; events?: EngineEvent[] }>(path.join(dir, f), {});
      const messages = data.messages ?? [];
      const events = data.events ?? [];
      const userTurns = messages.filter((m) => m.role === "user" && textOf(m.content).trim());
      return {
        id,
        startedAt: parseCallId(id),
        messages,
        events,
        outcome: outcomeOf(events, messages),
        callerTurns: userTurns.length,
        firstWords: userTurns.length ? textOf(userTurns[0].content).slice(0, 90) : "",
      };
    })
    .sort((a, b) => b.id.localeCompare(a.id));
}

export function call(id: string): CallLog | undefined {
  if (!/^[\w-]+$/.test(id)) return undefined; // no path tricks
  return calls().find((c) => c.id === id);
}

/** CALENDAR from the bot's .env ("local" or "google"): the dashboard must read the same place the bot writes. */
export function calendarMode(): "local" | "google" {
  const fromEnv = process.env.CALENDAR;
  if (fromEnv) return fromEnv === "google" ? "google" : "local";
  try {
    const env = fs.readFileSync(path.join(ROOT, ".env"), "utf-8");
    // The last CALENDAR line wins, as it does for the bot (python-dotenv).
    const all = [...env.matchAll(/^\s*CALENDAR\s*=\s*["']?(\w+)/gm)];
    return all.at(-1)?.[1] === "google" ? "google" : "local";
  } catch {
    return "local";
  }
}

// Local calendar mode keeps logs/bookings.json. With Google Calendar, bookings are rebuilt from
// what each call recorded (an old bookings.json from local mode or demo data is ignored).
export function bookings(): Booking[] {
  const file = path.join(LOGS, "bookings.json");
  if (calendarMode() === "local" && fs.existsSync(file)) {
    return readJson<Booking[]>(file, []).sort((a, b) => a.start.localeCompare(b.start));
  }
  const live = new Map<string, Booking>();
  for (const c of [...calls()].reverse()) {
    for (const e of c.events) {
      if (e.kind === "booked") {
        const b = e.booking as Booking;
        live.set(b.booking_id, b);
        if (typeof e.replaced === "string") live.delete(e.replaced);
      }
      if (e.kind === "cancelled" && typeof e.booking_id === "string") live.delete(e.booking_id);
    }
  }
  return [...live.values()].sort((a, b) => a.start.localeCompare(b.start));
}

export type LatencyStats = { turns: number; p50: number; p95: number; under500: number };

function percentile(sorted: number[], p: number): number {
  if (!sorted.length) return NaN;
  const k = ((sorted.length - 1) * p) / 100;
  const lo = Math.floor(k);
  const hi = Math.min(lo + 1, sorted.length - 1);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (k - lo);
}

export function latency(lastTurns = 200): LatencyStats {
  const totals = readLines(path.join(LOGS, "latency.jsonl"))
    .map((l) => {
      try {
        const r = JSON.parse(l);
        return r.measured_from === "client_connected" ? null : (r.total_secs as number | null);
      } catch {
        return null;
      }
    })
    .filter((x): x is number => typeof x === "number")
    .slice(-lastTurns)
    .map((s) => s * 1000);
  const sorted = [...totals].sort((a, b) => a - b);
  return {
    turns: totals.length,
    p50: percentile(sorted, 50),
    p95: percentile(sorted, 95),
    under500: totals.filter((t) => t <= 500).length,
  };
}

export type SentMessage = { ts: string; channel: string; to: string; ok: boolean; text: string; detail?: string };

export function messages(limit = 20): SentMessage[] {
  return readLines(path.join(LOGS, "messages.log"))
    .slice(-limit)
    .map((l) => {
      try {
        return JSON.parse(l) as SentMessage;
      } catch {
        return null;
      }
    })
    .filter((m): m is SentMessage => m !== null)
    .reverse();
}

// ---------- formatting in the clinic's timezone ----------

export function dayKey(d: Date, tz: string): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
}

export function fmtTime(d: Date, tz: string): string {
  return new Intl.DateTimeFormat("en-IN", { timeZone: tz, hour: "numeric", minute: "2-digit", hour12: true }).format(d);
}

export function fmtDay(d: Date, tz: string): string {
  return new Intl.DateTimeFormat("en-IN", { timeZone: tz, weekday: "short", day: "numeric", month: "short" }).format(d);
}

export function spacedPhone(p: string): string {
  return p.length === 10 ? `${p.slice(0, 5)} ${p.slice(5)}` : p;
}

export function fmtLongDay(d: Date, tz: string): string {
  return new Intl.DateTimeFormat("en-IN", { timeZone: tz, weekday: "long", day: "numeric", month: "long" }).format(d);
}

/** "today", "yesterday", or "Sun 13 Dec", in the clinic's timezone. */
export function relDay(d: Date, tz: string, now = new Date()): string {
  const k = dayKey(d, tz);
  if (k === dayKey(now, tz)) return "today";
  if (k === dayKey(new Date(now.getTime() - 86_400_000), tz)) return "yesterday";
  return fmtDay(d, tz);
}

/** Minutes since midnight, in the clinic's timezone. */
export function minutesOfDay(d: Date, tz: string): number {
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
    .formatToParts(d);
  const get = (t: string) => Number(parts.find((p) => p.type === t)?.value ?? 0);
  return get("hour") * 60 + get("minute");
}

/** A day key ("2026-12-14") moved by n days. */
export function shiftDay(key: string, n: number): string {
  const d = new Date(`${key}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

/** Noon of that day in the clinic's timezone, as a Date (safe for formatting the day). */
export function dayDate(key: string): Date {
  return new Date(`${key}T12:00:00+05:30`);
}

export type DayHours = { closed: string | null; periods: [number, number][] };

/** Opening hours for a day, as minute ranges, with holidays and special hours applied. */
export function hoursOn(key: string, biz: Business): DayHours {
  const toMin = (t: string) => {
    const [h, m] = t.split(":").map(Number);
    return h * 60 + m;
  };
  if (biz.holidays?.[key]) return { closed: biz.holidays[key], periods: [] };
  const raw = biz.special_hours?.[key] ??
    biz.hours?.[["sun", "mon", "tue", "wed", "thu", "fri", "sat"][new Date(`${key}T12:00:00Z`).getUTCDay()]] ?? [];
  const periods = raw.map(([a, b]) => [toMin(a), toMin(b)] as [number, number]);
  return { closed: periods.length ? null : "Closed", periods };
}

export function clockOf(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return `${h % 12 || 12}${m ? `:${String(m).padStart(2, "0")}` : ""} ${h < 12 ? "am" : "pm"}`;
}

/** Calls in the last `hours` hours, newest first. */
export function recentCalls(hours: number, now = new Date()): CallLog[] {
  const since = now.getTime() - hours * 3_600_000;
  return calls().filter((c) => c.startedAt && c.startedAt.getTime() >= since);
}

export const NEEDS_PERSON: Outcome[] = ["transferred", "error", "no booking"];

/** booking id -> id of the call that made it, so an appointment can open its conversation. */
export function bookingSources(): Map<string, string> {
  const map = new Map<string, string>();
  for (const c of calls()) {
    for (const e of c.events) {
      if (e.kind === "booked") {
        const b = e.booking as Booking | undefined;
        if (b?.booking_id && !map.has(b.booking_id)) map.set(b.booking_id, c.id);
      }
    }
  }
  return map;
}

/** One plain sentence saying what happened on the call. */
export function callSummary(c: CallLog, tz: string): string {
  const booked = [...c.events].reverse().find((e) => e.kind === "booked")?.booking as Booking | undefined;
  const when = (b: Booking) => `${fmtDay(new Date(b.start), tz)}, ${fmtTime(new Date(b.start), tz)}`;
  const handover = c.events.find((e) => e.kind === "handover");
  switch (c.outcome) {
    case "booked":
      return booked ? `Booked ${booked.service} for ${booked.name}, ${when(booked)}` : "Made a booking";
    case "rescheduled":
      return booked ? `Moved ${booked.name}'s ${booked.service} to ${when(booked)}` : "Moved a booking";
    case "cancelled":
      return "Cancelled an appointment";
    case "transferred":
      return handover?.reason ? `Wanted a person: ${String(handover.reason)}` : "Asked to speak to a person";
    case "info only":
      return "Asked about the clinic";
    case "error":
      return "Something failed during the call";
    default:
      return c.callerTurns ? "Ended without booking" : "Caller didn't speak";
  }
}

/** What a tool call did, in words staff understand. */
export function toolStep(name: string, argsJson: string): string {
  let a: Record<string, unknown> = {};
  try {
    a = JSON.parse(argsJson);
  } catch {
    /* keep empty */
  }
  const s = (k: string) => (a[k] == null ? "" : String(a[k]));
  const date = (v: string) =>
    /^\d{4}-\d{2}-\d{2}$/.test(v)
      ? new Intl.DateTimeFormat("en-IN", { timeZone: "UTC", weekday: "short", day: "numeric", month: "short" })
          .format(new Date(`${v}T12:00:00Z`))
      : v;
  const time = (v: string) => {
    const m = v.match(/^(\d{1,2}):(\d{2})$/);
    return m ? clockOf(Number(m[1]) * 60 + Number(m[2])) : v;
  };
  switch (name) {
    case "check_availability":
      return `Checked free times${s("service") ? ` for ${s("service")}` : ""}${s("date") ? ` on ${date(s("date"))}` : ""}`;
    case "prepare_booking":
      return `Prepared a booking for ${s("name").replace(/\s*\(.*\)\s*$/, "") || "the caller"}${s("time") ? ` at ${time(s("time"))}` : ""}`;
    case "confirm_booking":
      return "Confirmed the booking";
    case "find_booking":
      return "Looked up the caller's appointments";
    case "cancel_booking":
      return "Cancelled the appointment";
    case "business_info":
      return `Looked up clinic information${s("topic") ? ` (${s("topic")})` : ""}`;
    case "transfer_to_human":
      return `Transferred to a person${s("reason") ? `: ${s("reason")}` : ""}`;
    default:
      return name.replace(/_/g, " ");
  }
}
