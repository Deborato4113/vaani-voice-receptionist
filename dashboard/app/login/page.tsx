import { business } from "@/lib/data";
import { passwordSet } from "@/lib/session";
import LoginForm from "./LoginForm";
import { Live, Word } from "./Voice";

export const dynamic = "force-dynamic";

/** Sign-in. Nothing private here: no patients, bookings or counts until someone signs in. */
export default function LoginPage() {
  const biz = business();
  const agent = biz.agent_name ?? "Priya";
  const botUrl = (process.env.BOT_URL ?? "http://localhost:7860").replace(/\/$/, "");
  return (
    <div className="signin">
      <section className="signin-voice" aria-label="About Vaani">
        <div className="mark">
          <b>Vaani</b>
          <span>{biz.name}</span>
        </div>
        <Word />
        <p className="signin-about">
          <strong>{agent}</strong> answers the clinic&apos;s calls in the caller&apos;s own language, books straight into the
          clinic calendar, and hands over to the front desk when a person is needed.
        </p>
        <Live botUrl={botUrl} agent={agent} />
      </section>

      <section className="signin-panel">
        <h1>Staff sign-in</h1>
        <p className="lede">Appointments, calls and transcripts for {biz.name}.</p>
        {passwordSet() ? (
          <LoginForm />
        ) : (
          <p className="login-error">
            No dashboard password is set yet. Add <code>DASHBOARD_PASSWORD=…</code> to <code>dashboard/.env.local</code>,
            then restart the dashboard.
          </p>
        )}
        <p className="signin-note">Patients don&apos;t sign in here. They call {agent}, or use &ldquo;Call us&rdquo; on the clinic&apos;s website.</p>
      </section>
    </div>
  );
}
