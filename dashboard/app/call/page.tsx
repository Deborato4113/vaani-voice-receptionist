import { business } from "@/lib/data";
import CallPanel from "./CallPanel";

export const dynamic = "force-dynamic";

export default function CallPage() {
  const biz = business();
  const agent = biz.agent_name ?? "the receptionist";
  // Where the voice bot runs (python bot.py). Set BOT_URL if it isn't on this computer.
  const botUrl = (process.env.BOT_URL ?? "http://localhost:7860").replace(/\/$/, "");
  return (
    <>
      <div className="head">
        <div>
          <h1>Talk to {agent}</h1>
          <p className="lede">
            Call her from here with your microphone, just like a patient would. Bookings she makes are real, and the call
            is saved under Calls.
          </p>
        </div>
      </div>
      <CallPanel botUrl={botUrl} agentName={biz.agent_name ?? "Receptionist"} turnstileSiteKey={process.env.TURNSTILE_SITE_KEY} />
    </>
  );
}
