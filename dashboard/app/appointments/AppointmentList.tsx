"use client";

import Link from "next/link";
import { useMemo, useState } from "react";

export type Row = { id: string; time: string; name: string; service: string; phone: string; call: string | null };
export type Day = { key: string; title: string; note: string; rows: Row[] };

export default function AppointmentList({ days }: { days: Day[] }) {
  const [q, setQ] = useState("");
  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const digits = needle.replace(/\D/g, "");
    if (!needle) return days;
    return days
      .map((d) => ({
        ...d,
        rows: d.rows.filter((r) =>
          r.name.toLowerCase().includes(needle) || r.service.toLowerCase().includes(needle) ||
          (digits.length >= 3 && r.phone.replace(/\D/g, "").includes(digits))),
      }))
      .filter((d) => d.rows.length);
  }, [q, days]);

  return (
    <>
      <input
        className="search" type="search" value={q} onChange={(e) => setQ(e.target.value)}
        placeholder="Search appointments" aria-label="Search appointments" style={{ marginBottom: 26 }}
      />
      {days.length === 0 ? (
        <div className="blank">No upcoming appointments. Bookings made on calls will appear here.</div>
      ) : shown.length === 0 ? (
        <div className="blank">Nothing matches “{q}”.</div>
      ) : (
        <div className="days">
          {shown.map((d) => (
            <section className="day" key={d.key}>
              <h2>
                {d.title} <span className="n">{d.rows.length}</span>
                {d.note && <span className="note">{d.note}</span>}
              </h2>
              <ul className="agenda">
                {d.rows.map((r) => (
                  <li key={r.id}>
                    <span className="t">{r.time}</span>
                    <span className="p">{r.name}</span>
                    <span className="ph">{r.service}, {r.phone}</span>
                    <span className="src">{r.call && <Link href={`/calls/${r.call}`}>Open call</Link>}</span>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </>
  );
}
