import Link from "next/link";
import { OutcomeTag } from "../Outcome";
import { business, calls, callSummary, fmtTime, NEEDS_PERSON, relDay, type Outcome } from "@/lib/data";

export const dynamic = "force-dynamic";

const FILTERS: { key: string; label: string; match: (o: Outcome) => boolean }[] = [
  { key: "all", label: "All", match: () => true },
  { key: "attention", label: "Needs you", match: (o) => NEEDS_PERSON.includes(o) },
  { key: "booked", label: "Booked or moved", match: (o) => o === "booked" || o === "rescheduled" },
  { key: "cancelled", label: "Cancelled", match: (o) => o === "cancelled" },
  { key: "info", label: "Questions", match: (o) => o === "info only" },
];

export default async function Calls({ searchParams }: { searchParams: Promise<{ show?: string }> }) {
  const { show = "all" } = await searchParams;
  const filter = FILTERS.find((f) => f.key === show) ?? FILTERS[0];
  const biz = business();
  const tz = biz.timezone;
  const now = new Date();
  const all = calls();
  const list = all.filter((c) => filter.match(c.outcome));

  return (
    <>
      <div className="head">
        <div>
          <h1>Calls</h1>
          <p className="lede">
            <strong>{all.length} calls</strong> answered by {biz.agent_name ?? "the receptionist"}. Open one to read the conversation.
          </p>
        </div>
      </div>
      <nav className="filters" aria-label="Filter calls">
        {FILTERS.map((f) => (
          <Link key={f.key} href={f.key === "all" ? "/calls" : `/calls?show=${f.key}`}
                aria-current={f.key === filter.key ? "true" : undefined}>
            {f.label}
          </Link>
        ))}
      </nav>
      {list.length === 0 ? (
        <div className="blank" style={{ marginTop: 18 }}>
          {all.length === 0 ? <>No calls yet. <Link href="/call">Make a test call</Link>.</> : "No calls of this kind."}
        </div>
      ) : (
        <ul className="calls">
          {list.map((c) => (
            <li key={c.id}>
              <Link href={`/calls/${c.id}`}>
                <span className="when">{c.startedAt ? `${relDay(c.startedAt, tz, now)}, ${fmtTime(c.startedAt, tz)}` : c.id}</span>
                <OutcomeTag outcome={c.outcome} />
                <span className="sum">{callSummary(c, tz)}</span>
                {c.firstWords && <span className="quote">“{c.firstWords}”</span>}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
