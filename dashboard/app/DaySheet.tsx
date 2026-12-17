import Link from "next/link";
import { type Booking, type DayHours, clockOf, fmtTime, minutesOfDay } from "@/lib/data";

const PX_PER_MIN = 1.3;
const MIN_GAP = 15; // free gaps shorter than this aren't worth showing

type Props = {
  hours: DayHours;
  bookings: Booking[];
  tz: string;
  nowMinutes: number | null; // only for today
  sources: Map<string, string>;
};

/** The clinic's appointment book for one day, drawn to scale: sessions, appointments, free gaps, now. */
export default function DaySheet({ hours, bookings, tz, nowMinutes, sources }: Props) {
  if (hours.closed && !bookings.length) {
    return (
      <div className="closed-day">
        <b>{hours.closed === "Closed" ? "Clinic closed" : `Closed for ${hours.closed}`}</b>
        No appointments can be booked on this day.
      </div>
    );
  }
  const placed = bookings.map((b) => ({
    b,
    start: minutesOfDay(new Date(b.start), tz),
    end: minutesOfDay(new Date(b.end), tz),
  }));
  const outside = placed.filter((p) => !hours.periods.some(([a, z]) => p.start >= a && p.start < z));

  return (
    <>
      {hours.periods.map(([open, close], i) => {
        const inside = placed.filter((p) => p.start >= open && p.start < close).sort((x, y) => x.start - y.start);
        const gaps: [number, number][] = [];
        let cursor = open;
        for (const p of inside) {
          if (p.start - cursor >= MIN_GAP) gaps.push([cursor, p.start]);
          cursor = Math.max(cursor, p.end);
        }
        if (close - cursor >= MIN_GAP) gaps.push([cursor, close]);
        const y = (m: number) => (m - open) * PX_PER_MIN;
        const ticks: number[] = [];
        for (let m = Math.ceil(open / 30) * 30; m <= close; m += 30) ticks.push(m);
        if (!ticks.includes(open)) ticks.unshift(open);
        if (!ticks.includes(close)) ticks.push(close);
        const next = hours.periods[i + 1];

        return (
          <div key={open}>
            <div className="session" style={{ height: y(close) }}>
              {ticks.map((m) => (
                <div key={m}>
                  {(m % 60 === 0 || m === open || m === close) && (
                    <span className={`tick ${m % 60 === 0 ? "hour" : ""}`} style={{ top: y(m) }}>{clockOf(m)}</span>
                  )}
                  {m !== open && m !== close && <div className={`gridline ${m % 60 ? "half" : ""}`} style={{ top: y(m) }} />}
                </div>
              ))}
              {gaps.map(([a, z]) => (
                <div key={`g${a}`} className="free" style={{ top: y(a) + 2, height: y(z) - y(a) - 4 }}>
                  {z - a >= 25 ? `Free ${clockOf(a)} to ${clockOf(z)}` : "Free"}
                </div>
              ))}
              {inside.map(({ b, start, end }) => {
                const height = Math.max(y(end) - y(start) - 3, 22);
                const body = (
                  <>
                    <span className="who">{b.name}</span>
                    <span className="what">{b.service}</span>
                    <span className="when">{fmtTime(new Date(b.start), tz)}</span>
                  </>
                );
                const style = { top: y(start) + 1, height };
                const cls = `appt ${height < 44 ? "short" : ""}`;
                const from = sources.get(b.booking_id);
                return from ? (
                  <Link key={b.booking_id} href={`/calls/${from}`} className={cls} style={style}
                        title="Open the call that made this booking">{body}</Link>
                ) : (
                  <div key={b.booking_id} className={cls} style={style}>{body}</div>
                );
              })}
              {nowMinutes !== null && nowMinutes >= open && nowMinutes <= close && (
                <div className="now" style={{ top: y(nowMinutes) }} aria-label={`Now, ${clockOf(nowMinutes)}`} />
              )}
            </div>
            {next && <div className="break">Closed {clockOf(close)} to {clockOf(next[0])}</div>}
          </div>
        );
      })}
      {outside.length > 0 && (
        <div className="break">
          Outside opening hours:{" "}
          {outside.map((p) => `${p.b.name} at ${fmtTime(new Date(p.b.start), tz)}`).join(", ")}
        </div>
      )}
    </>
  );
}

/** "Open now, until 1:30 pm" and similar, for today's sheet. */
export function openState(hours: DayHours, now: number | null): string {
  if (hours.closed) return hours.closed === "Closed" ? "Closed today" : `Closed for ${hours.closed}`;
  if (now === null) return `Open ${clockOf(hours.periods[0][0])} to ${clockOf(hours.periods.at(-1)![1])}`;
  for (const [i, [a, z]] of hours.periods.entries()) {
    if (now < a) return i === 0 ? `Opens at ${clockOf(a)}` : `On break, back at ${clockOf(a)}`;
    if (now < z) return `Open now, until ${clockOf(z)}`;
  }
  return "Closed for the day";
}
