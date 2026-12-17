import type { Metadata } from "next";
import { business, NEEDS_PERSON, recentCalls } from "@/lib/data";
import Rail from "./Rail";
import { css } from "./theme";

export const metadata: Metadata = {
  title: "Vaani",
  description: "Appointments and calls handled by the voice receptionist",
};

export const dynamic = "force-dynamic";

export default function RootLayout({ children }: { children: React.ReactNode }) {
  const biz = business();
  // Where the voice bot runs (python bot.py). Set BOT_URL if it isn't on this computer.
  const botUrl = (process.env.BOT_URL ?? "http://localhost:7860").replace(/\/$/, "");
  const needs = recentCalls(24).filter((c) => NEEDS_PERSON.includes(c.outcome)).length;
  return (
    <html lang="en">
      <head>
        <link rel="preload" href="/fonts/anek-latin-latin-standard-normal.woff2" as="font" type="font/woff2" crossOrigin="" />
        <style dangerouslySetInnerHTML={{ __html: css }} />
      </head>
      <body>
        <div className="frame">
          <Rail clinic={biz.name} agent={biz.agent_name ?? "Receptionist"} botUrl={botUrl} needs={needs} />
          <main className="page">{children}</main>
        </div>
      </body>
    </html>
  );
}
