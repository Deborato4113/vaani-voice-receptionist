import Link from "next/link";
import { notFound } from "next/navigation";
import { OutcomeTag } from "../../Outcome";
import { business, call, callSummary, fmtLongDay, fmtTime, textOf, toolStep } from "@/lib/data";

export const dynamic = "force-dynamic";

export default async function CallPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const c = call(id);
  if (!c) notFound();
  const biz = business();
  const tz = biz.timezone;
  const agent = biz.agent_name ?? "Receptionist";

  return (
    <>
      <Link className="back" href="/calls">Back to calls</Link>
      <div className="callhead">
        <OutcomeTag outcome={c.outcome} />
        <h1>{callSummary(c, tz)}</h1>
        <p className="lede">
          {c.startedAt ? `${fmtLongDay(c.startedAt, tz)}, ${fmtTime(c.startedAt, tz)}. ` : ""}
          The caller spoke {c.callerTurns} {c.callerTurns === 1 ? "time" : "times"}.
        </p>
      </div>

      <div className="convo">
        {c.messages.length === 0 && <div className="blank">Nothing was said on this call.</div>}
        {c.messages.map((m, i) => {
          if (m.role === "tool") return null; // results are summarised by the step before them
          const text = textOf(m.content).trim();
          return (
            <div key={i} style={{ display: "contents" }}>
              {text && (m.role === "user" || m.role === "assistant") && (
                <div className={`say ${m.role === "user" ? "caller" : "agent"}`}>
                  <span className="by">{m.role === "user" ? "Caller" : agent}</span>
                  {text}
                </div>
              )}
              {m.tool_calls?.map((t, j) => (
                <div key={j} className="step">{toolStep(t.function.name, t.function.arguments)}</div>
              ))}
            </div>
          );
        })}
      </div>

      <details className="raw">
        <summary>Technical details</summary>
        <pre>{JSON.stringify({ id: c.id, events: c.events, messages: c.messages }, null, 2)}</pre>
      </details>
    </>
  );
}
