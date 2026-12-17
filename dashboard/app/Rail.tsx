"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

type Props = { clinic: string; agent: string; botUrl: string; needs: number };

export default function Rail({ clinic, agent, botUrl, needs }: Props) {
  const path = usePathname();
  const items = [
    { href: "/", label: "Today", count: needs },
    { href: "/appointments", label: "Appointments" },
    { href: "/calls", label: "Calls" },
    { href: "/call", label: `Talk to ${agent}` },
  ];
  if (path.startsWith("/embed") || path === "/login") return null; // the website widget and sign-in have no menu
  const current = (href: string) =>
    href === "/" ? path === "/" : path === href || path.startsWith(`${href}/`);

  return (
    <aside className="rail">
      <Link href="/" className="mark">
        <b>Vaani</b>
        <span>{clinic}</span>
      </Link>
      <nav className="nav" aria-label="Main">
        {items.map((i) => (
          <Link key={i.href} href={i.href} aria-current={current(i.href) ? "page" : undefined}>
            {i.label}
            {i.count ? <span className="count" title={`${i.count} calls need a person`}>{i.count}</span> : null}
          </Link>
        ))}
      </nav>
      <Presence agent={agent} botUrl={botUrl} />
      <form action="/api/logout" method="post" className="signout">
        <button type="submit">Sign out</button>
      </form>
      <AutoRefresh />
    </aside>
  );
}

/** Whether the voice bot is running, checked every 15 seconds. */
function Presence({ agent, botUrl }: { agent: string; botUrl: string }) {
  const [up, setUp] = useState<boolean | null>(null);
  useEffect(() => {
    let stop = false;
    const check = async () => {
      try {
        const r = await fetch(`${botUrl}/status`, { cache: "no-store" });
        if (!stop) setUp(r.ok);
      } catch {
        if (!stop) setUp(false);
      }
    };
    check();
    const t = setInterval(check, 15_000);
    return () => {
      stop = true;
      clearInterval(t);
    };
  }, [botUrl]);

  return (
    <div className="presence" role="status">
      <div className="state">
        <span className={`dot ${up === null ? "" : up ? "on" : "off"}`} />
        {up === null ? "Checking…" : up ? `${agent} is answering` : `${agent} is offline`}
      </div>
      {up === false && <p>Start her with <code>python bot.py</code></p>}
    </div>
  );
}

/** Re-reads the bot's logs every 30 seconds while the tab is visible (not during a test call). */
function AutoRefresh() {
  const router = useRouter();
  const path = usePathname();
  useEffect(() => {
    if (path === "/call") return;
    const t = setInterval(() => {
      if (document.visibilityState === "visible") router.refresh();
    }, 30_000);
    return () => clearInterval(t);
  }, [router, path]);
  return null;
}
