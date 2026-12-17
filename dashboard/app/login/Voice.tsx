"use client";

import { useEffect, useState } from "react";

// "Vaani" means voice. It changes script the way Priya changes language to match a caller.
const WORDS = [
  { text: "वाणी", lang: "hi", gloss: <>voice, in <b>Hindi</b></> },
  { text: "বাণী", lang: "bn", gloss: <>voice, in <b>Bengali</b></> },
  { text: "Vaani", lang: "en", gloss: <>the receptionist who answers in <b>your caller&apos;s language</b></> },
];

export function Word() {
  const [i, setI] = useState(0);
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const t = setInterval(() => setI((n) => (n + 1) % WORDS.length), 2800);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="word">
      <div className="word-stage" aria-hidden="true">
        {WORDS.map((w, k) => (
          <span key={w.text} lang={w.lang} data-on={k === i}>{w.text}</span>
        ))}
      </div>
      <p className="word-gloss" aria-live="off">{WORDS[i].gloss}</p>
      <span className="sr-only">Vaani: voice, in Hindi and Bengali</span>
    </div>
  );
}

/** Whether the voice bot is running: public information, checked every 15 seconds. */
export function Live({ botUrl, agent }: { botUrl: string; agent: string }) {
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
  const text = up === null ? `Checking on ${agent}…` : up ? `${agent} is answering calls right now` : `${agent} is offline`;
  return (
    <p className="signin-live" data-up={up === null ? undefined : String(up)} role="status">
      <i aria-hidden="true" />
      <span>{text}</span>
    </p>
  );
}
