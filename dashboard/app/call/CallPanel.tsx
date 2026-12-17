"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import type { PipecatClient, TransportState } from "@pipecat-ai/client-js";

type Line = { id: string; who: "caller" | "agent"; text: string; final: boolean };
type Phase = "checking" | "offline" | "idle" | "connecting" | "live" | "ended";

/** The bot server's own reason when it refuses a call (see receptionist/guard.py), or a plain one. */
function refusalText(msg: string, agent: string): string {
  const m = msg.match(/"error"\s*:\s*"([^"]+)"/);
  if (m) return m[1];
  for (const known of ["Too many calls from here", "on other calls", "all her calls for today", "not a robot"]) {
    if (msg.includes(known)) return msg.slice(msg.indexOf(known)).split(/["}]/)[0];
  }
  return `${agent} can't take this call right now. Please try again in a little while.`;
}

type Turnstile = {
  render: (el: HTMLElement, opts: Record<string, unknown>) => string;
  reset: (id: string) => void;
};

export default function CallPanel({ botUrl, agentName, turnstileSiteKey }:
  { botUrl: string; agentName: string; turnstileSiteKey?: string }) {
  // Cloudflare Turnstile (optional): proves a human is calling before the bot spends credits.
  const [human, setHuman] = useState<string | null>(null);
  const turnstileBox = useRef<HTMLDivElement | null>(null);
  const turnstileId = useRef<string | null>(null);
  useEffect(() => {
    if (!turnstileSiteKey) return;
    const draw = () => {
      const ts = (window as unknown as { turnstile?: Turnstile }).turnstile;
      if (!ts || !turnstileBox.current || turnstileId.current) return;
      turnstileId.current = ts.render(turnstileBox.current, {
        sitekey: turnstileSiteKey,
        callback: (token: string) => setHuman(token),
        "expired-callback": () => setHuman(null),
        "error-callback": () => setHuman(null),
      });
    };
    if ((window as unknown as { turnstile?: Turnstile }).turnstile) return draw();
    const script = document.createElement("script");
    script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
    script.async = true;
    script.onload = draw;
    document.head.appendChild(script);
  }, [turnstileSiteKey]);
  const needsCheck = !!turnstileSiteKey && !human;

  const [phase, setPhase] = useState<Phase>("checking");
  const [lines, setLines] = useState<Line[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [muted, setMuted] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [agentTalking, setAgentTalking] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const client = useRef<PipecatClient | null>(null);
  const hangingUp = useRef(false);
  const meter = useRef<{ ctx: AudioContext; timer: number } | null>(null);

  // Mic level for the meter, measured from your own mic track in the browser.
  function watchMic(track: MediaStreamTrack) {
    stopMeter();
    const ctx = new AudioContext();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    ctx.createMediaStreamSource(new MediaStream([track])).connect(analyser);
    const buf = new Float32Array(analyser.fftSize);
    const timer = window.setInterval(() => {
      analyser.getFloatTimeDomainData(buf);
      let sum = 0;
      for (const v of buf) sum += v * v;
      setMicLevel(Math.sqrt(sum / buf.length));
    }, 80);
    meter.current = { ctx, timer };
  }

  function stopMeter() {
    if (!meter.current) return;
    clearInterval(meter.current.timer);
    meter.current.ctx.close().catch(() => undefined);
    meter.current = null;
    setMicLevel(0);
  }
  const audio = useRef<HTMLAudioElement | null>(null);
  const transcript = useRef<HTMLDivElement | null>(null);

  // Is the bot running?
  const checkBot = useCallback(async () => {
    setPhase((p) => (p === "live" || p === "connecting" ? p : "checking"));
    try {
      const r = await fetch(`${botUrl}/status`, { cache: "no-store" });
      setPhase((p) => (p === "live" || p === "connecting" ? p : r.ok ? (p === "ended" ? "ended" : "idle") : "offline"));
    } catch {
      setPhase((p) => (p === "live" || p === "connecting" ? p : "offline"));
    }
  }, [botUrl]);

  useEffect(() => {
    checkBot();
  }, [checkBot]);

  // Call timer
  useEffect(() => {
    if (phase !== "live") return;
    const t = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [phase]);

  // Keep the newest line in view
  useEffect(() => {
    transcript.current?.scrollTo({ top: transcript.current.scrollHeight, behavior: "smooth" });
  }, [lines]);

  // Hang up if the page is closed mid-call
  useEffect(() => () => {
    client.current?.disconnect();
    stopMeter();
  }, []);

  const upsertCaller = (text: string, final: boolean) =>
    setLines((ls) => {
      const last = ls[ls.length - 1];
      if (last && last.who === "caller" && !last.final) {
        // Replace the in-progress transcript with the newer one
        return [...ls.slice(0, -1), { ...last, text, final }];
      }
      return [...ls, { id: `c${Date.now()}${Math.random()}`, who: "caller", text, final }];
    });

  const addAgent = (segment: string, text: string) =>
    setLines((ls) => (ls.some((l) => l.id === segment) ? ls : [...ls, { id: segment, who: "agent", text, final: true }]));

  async function startCall() {
    setError(null);
    setLines([]);
    setSeconds(0);
    setMuted(false);
    hangingUp.current = false;
    setPhase("connecting");
    try {
      // Loaded only in the browser, when a call starts.
      const { PipecatClient } = await import("@pipecat-ai/client-js");
      const { SmallWebRTCTransport, WavMediaManager } = await import("@pipecat-ai/small-webrtc-transport");
      let segment = 0;
      const pc = new PipecatClient({
        // WavMediaManager handles the mic in the browser itself; the default one downloads
        // extra code from Daily's servers first, which fails on blocked or offline networks.
        transport: new SmallWebRTCTransport({ mediaManager: new WavMediaManager() }),
        enableMic: true,
        enableCam: false,
        callbacks: {
          onTransportStateChanged: (state: TransportState) => {
            if (state === "ready") setPhase("live");
            if (state === "disconnected" || state === "error") {
              stopMeter();
              setPhase((p) => (p === "live" || p === "connecting" ? "ended" : p));
            }
          },
          onTrackStarted: (track, participant) => {
            if (track.kind === "audio" && participant?.local) watchMic(track);
            // The receptionist's voice. Your own mic is reported as local; the bot's track
            // arrives with no participant at all, so anything not local is the bot.
            if (track.kind === "audio" && !participant?.local && audio.current) {
              audio.current.srcObject = new MediaStream([track]);
              audio.current.play().catch(() => undefined);
            }
          },
          onUserInput: (data) => {
            if (data.input_type === "transcription" && data.text.trim()) upsertCaller(data.text, data.final);
          },
          onBotOutput: (data) => {
            const status = (data as { spoken_status?: string }).spoken_status;
            if (!data.text?.trim() || (status && status !== "new")) return;
            const id = `a${(data as { segment_id?: number }).segment_id ?? `x${segment++}`}`;
            addAgent(id, data.text);
          },
          onBotStartedSpeaking: () => setAgentTalking(true),
          onBotStoppedSpeaking: () => setAgentTalking(false),
          onError: (message) => {
            const text = (message.data as { error?: string } | undefined)?.error ?? "Something went wrong";
            const fatal = (message.data as { fatal?: boolean } | undefined)?.fatal;
            if (fatal) setError(text);
          },
          onDisconnected: () => setPhase((p) => (p === "live" || p === "connecting" ? "ended" : p)),
        },
      });
      client.current = pc;
      const token = human;
      if (turnstileSiteKey) {
        // A token works once: get a fresh one ready for the next call.
        setHuman(null);
        const ts = (window as unknown as { turnstile?: Turnstile }).turnstile;
        if (ts && turnstileId.current) ts.reset(turnstileId.current);
      }
      await pc.startBotAndConnect({
        endpoint: `${botUrl}/start`,
        requestData: {
          createDailyRoom: false, enableDefaultIceServers: true, transport: "webrtc",
          ...(token ? { body: { turnstile: token } } : {}),
        },
      });
    } catch (e) {
      if (hangingUp.current) return; // you hung up before the receptionist was ready: not an error
      // A refused /start comes back as the HTTP response itself: read the bot server's reason.
      let msg = e instanceof Error ? e.message : String(e);
      if (typeof Response !== "undefined" && e instanceof Response) {
        const body = (await e.json().catch(() => null)) as { error?: string } | null;
        msg = `${e.status} ${body?.error ? JSON.stringify({ error: body.error }) : e.statusText}`;
      }
      setError(
        /permission|NotAllowed/i.test(msg)
          ? "Microphone access was blocked. Allow it in the browser's address bar and try again."
          : /429|Too many|other calls|for today|robot/i.test(msg)
            ? refusalText(msg, agentName)
            : `Couldn't connect: ${msg}`,
      );
      setPhase("idle");
      await client.current?.disconnect().catch(() => undefined);
      client.current = null;
      checkBot();
    }
  }

  async function endCall() {
    hangingUp.current = true;
    stopMeter();
    await client.current?.disconnect().catch(() => undefined);
    client.current = null;
    setAgentTalking(false);
    setPhase("ended");
  }

  function toggleMute() {
    if (!client.current) return;
    const next = !muted;
    client.current.enableMic(!next);
    setMuted(next);
  }

  // Press M to mute or unmute during a call.
  useEffect(() => {
    if (phase !== "live") return;
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLElement && /INPUT|TEXTAREA/.test(e.target.tagName);
      if (!typing && e.key.toLowerCase() === "m" && !e.metaKey && !e.ctrlKey) toggleMute();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const mmss = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  const statusText: Record<Phase, string> = {
    checking: "Checking if she's online…",
    offline: "Offline",
    idle: "Ready to take your call",
    connecting: "Calling…",
    live: muted ? "You're muted" : agentTalking ? "Speaking" : "Listening",
    ended: "Call ended",
  };
  // Five bars that follow your voice.
  const level = muted ? 0 : Math.min(1, Math.sqrt(micLevel) * 2.2);
  const bars = [0.45, 0.8, 1, 0.75, 0.5].map((w) => 4 + Math.round(level * w * 22));

  return (
    <div className="callroom">
      <div className="phone">
        <div className={`face ${phase === "live" ? "live" : ""} ${agentTalking ? "speaking" : ""}`} aria-hidden>
          {agentName.slice(0, 1).toUpperCase()}
        </div>
        <div className="name">{agentName}</div>
        <div className="status" role="status">
          {statusText[phase]}
          {phase === "live" && <span className="clock">{mmss}</span>}
        </div>

        {phase === "live" && (
          <div className={`bars ${muted ? "muted" : ""}`} aria-label="Your microphone level">
            {bars.map((h, i) => <span key={i} style={{ height: h }} />)}
          </div>
        )}

        <div className="actions">
          {turnstileSiteKey && (phase === "idle" || phase === "ended") && <div ref={turnstileBox} className="turnstile" />}
          {(phase === "idle" || phase === "ended") && (
            <button className="btn primary" onClick={startCall} disabled={needsCheck}
                    title={needsCheck ? "Complete the check first" : undefined}>
              {phase === "ended" ? "Call again" : `Call ${agentName}`}
            </button>
          )}
          {phase === "connecting" && <button className="btn danger" onClick={endCall}>Cancel</button>}
          {phase === "live" && (
            <>
              <button className={`btn ${muted ? "toggled" : ""}`} onClick={toggleMute} aria-pressed={muted}>
                {muted ? "Unmute" : "Mute"}
              </button>
              <button className="btn danger" onClick={endCall}>Hang up</button>
            </>
          )}
          {phase === "offline" && <button className="btn" onClick={checkBot}>Check again</button>}
          {phase === "checking" && <button className="btn" disabled>Call {agentName}</button>}
        </div>

        {phase === "live" && <p className="kbd">Press M to mute</p>}
        {phase === "offline" && (
          <p className="tip">
            Start {agentName} in another terminal with <code>python bot.py</code>, then check again.
            This page looks for her at {botUrl}.
          </p>
        )}
        {error && <p className="tip bad">{error}</p>}
        {phase === "ended" && lines.length > 0 && (
          <p className="tip">
            This call is saved. <Link href="/calls">Open it in Calls</Link>.
          </p>
        )}
      </div>

      <div className={`transcript ${lines.length === 0 ? "empty" : ""}`} ref={transcript} aria-live="polite">
        {lines.length === 0 ? (
          phase === "live" ? (
            <div className="ideas"><h3>Say hello</h3>The conversation will appear here as you talk.</div>
          ) : (
            <div className="ideas">
              <h3>Talk to her the way a patient would</h3>
              <ul>
                <li>“I&apos;d like a cleaning next Monday evening.”</li>
                <li>“Kal subah doctor ko dikhana hai, koi slot hai?”</li>
                <li>“I need to move my appointment to Saturday.”</li>
                <li>“Do you take cashless insurance?”</li>
              </ul>
            </div>
          )
        ) : (
          lines.map((l) => (
            <div key={l.id} className={`say ${l.who === "caller" ? "caller" : "agent"} ${l.final ? "" : "interim"}`}>
              <span className="by">{l.who === "caller" ? "You" : agentName}</span>
              {l.text}
            </div>
          ))
        )}
      </div>
      <audio ref={audio} autoPlay />
    </div>
  );
}
