import { business } from "@/lib/data";
import CallPanel from "../call/CallPanel";

export const dynamic = "force-dynamic";

/** The call window shown inside the "Call us" widget (see public/embed.js). No menu, no dashboard. */
export default function EmbedPage() {
  const biz = business();
  const agent = biz.agent_name ?? "Receptionist";
  const botUrl = (process.env.BOT_URL ?? "http://localhost:7860").replace(/\/$/, "");
  return (
    <div className="embed-root">
      <div className="embed-head">
        <b>{biz.name}</b>
        <span>Talk to {agent}, our receptionist</span>
      </div>
      <CallPanel botUrl={botUrl} agentName={agent} turnstileSiteKey={process.env.TURNSTILE_SITE_KEY} />
    </div>
  );
}
