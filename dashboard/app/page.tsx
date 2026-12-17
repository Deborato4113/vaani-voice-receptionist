import Link from "next/link";
import DaySheet, { openState } from "./DaySheet";
import { OutcomeTag } from "./Outcome";
import {
  bookingSources, bookings, business, callSummary, dayDate, dayKey, fmtLongDay, fmtTime, hoursOn, latency,
  messages, minutesOfDay, NEEDS_PERSON, recentCalls, relDay, shiftDay, spacedPhone,
} from "@/lib/data";

export const dynamic = "force-dynamic";

function plural(n: number, one: string, many = `${one}s`) {
  return `${n} ${n === 1 ? one : many}`;
}

export default async function Today({ searchParams }: { searchParams: Promise<{ day?: string }> }) {
  const biz = business();
  const tz = biz.timezone;
  const agent = biz.agent_name ?? "The receptionist";
  const now = new Date();
  const todayKey = dayKey(now, tz);
  const { day: asked } = await searchParams;
  const key = asked && /^\d{4}-\d{2}-\d{2}$/.test(asked) ? asked : todayKey;
  const isToday = key === todayKey;

  const dayBookings = bookings().filter((b) => dayKey(new Date(b.start), tz) === key);
  const hours = hoursOn(key, biz);
  const nowMin = isToday ? minutesOfDay(now, tz) : null;
  const sources = bookingSources();

  const lastDay = recentCalls(24, now);
  const needs = lastDay.filter((c) => NEEDS_PERSON.includes(c.outcome));
  const handled = lastDay.length - needs.length;
  const recent = lastDay.filter((c) => !NEEDS_PERSON.includes(c.outcome)).slice(0, 5);
  const sent = messages(4);
  const lat = latency();

  const label = isToday ? "today" : key === shiftDay(todayKey, 1) ? "tomorrow" : "on this day";

  return (
    <>
      <div className="head">
        <div>
          <h1>{fmtLongDay(dayDate(key), tz)}</h1>
          <p className="lede">
            <strong>{plural(dayBookings.length, "appointment")}</strong> {label}.{" "}
            {isToday && (lastDay.length ? (
              <>
                In the last 24 hours {agent} answered {plural(lastDay.length, "call")} and handled {handled} on her own
                {needs.length ? <>; <span className="warn">{needs.length} need{needs.length === 1 ? "s" : ""} you</span>.</> : "."}
              </>
            ) : <>No calls in the last 24 hours.</>)}
          </p>
        </div>
        <div className="head-tools">
          <nav className="stepper" aria-label="Change day">
            <Link href={`/?day=${shiftDay(key, -1)}`}>Previous day</Link>
            {!isToday && <Link href="/">Today</Link>}
            <Link href={`/?day=${shiftDay(key, 1)}`}>Next day</Link>
          </nav>
          <Link className="btn primary" href="/call">Call {agent}</Link>
        </div>
      </div>

      <div className="today">
        <section className="sheet" aria-label="Day sheet">
          <div className="sheet-head">
            <h2>Day sheet</h2>
            <span className="muted small">{isToday ? openState(hours, nowMin) : openState(hours, null)}</span>
          </div>
          <DaySheet hours={hours} bookings={dayBookings} tz={tz} nowMinutes={nowMin} sources={sources} />
        </section>

        <div className="side">
          <section>
            <h2>Needs you</h2>
            {needs.length === 0 ? (
              <p className="calm">Nothing to follow up. {agent} handled every call in the last 24 hours.</p>
            ) : (
              <ul className="list needs">
                {needs.map((c) => (
                  <li key={c.id}>
                    <Link className="row" href={`/calls/${c.id}`}>
                      <span className="line">{callSummary(c, tz)}</span>
                      <span className="meta">{c.startedAt ? `${relDay(c.startedAt, tz, now)}, ${fmtTime(c.startedAt, tz)}` : ""}</span>
                      {c.firstWords && <span className="quote">“{c.firstWords}”</span>}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section>
            <h2>Handled by {agent}</h2>
            {recent.length === 0 ? (
              <p className="calm">No calls yet. <Link href="/call">Make a test call</Link> to see one here.</p>
            ) : (
              <ul className="list">
                {recent.map((c) => (
                  <li key={c.id}>
                    <Link className="row" href={`/calls/${c.id}`}>
                      <span className="line">{callSummary(c, tz)}</span>
                      <span className="meta">{c.startedAt ? `${relDay(c.startedAt, tz, now)}, ${fmtTime(c.startedAt, tz)}` : ""}</span>
                      <span className="quote"><OutcomeTag outcome={c.outcome} /></span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
            {lastDay.length > recent.length + needs.length && (
              <p className="small"><Link href="/calls">All calls</Link></p>
            )}
          </section>

          <section>
            <h2>Messages sent</h2>
            {sent.length === 0 ? (
              <p className="calm">Confirmations and reminders will appear here.</p>
            ) : (
              <ul className="list">
                {sent.map((m, i) => (
                  <li key={i}>
                    <div className="row">
                      <span className="line">{spacedPhone(m.to)}</span>
                      <span className="meta">
                        {m.ok ? `${relDay(new Date(m.ts), tz, now)}, ${fmtTime(new Date(m.ts), tz)}` : <span className="tag error">Not sent</span>}
                      </span>
                      <span className="quote">{m.text}</span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
            {lat.turns > 0 && (
              <p className="speed">
                {agent} usually replies in <b>{(lat.p50 / 1000).toFixed(1)} s</b>; the slowest 5% take{" "}
                {(lat.p95 / 1000).toFixed(1)} s ({plural(lat.turns, "reply", "replies")} measured).
              </p>
            )}
          </section>
        </div>
      </div>
    </>
  );
}
