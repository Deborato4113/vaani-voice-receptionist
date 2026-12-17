// The dashboard's styles, put straight into the page as a <style> tag.
// (A separate .css file sometimes fails to load from the Next.js dev server on
// Windows, which leaves the page as plain text; inline styles can't fail that way.)
//
// Type: Anek (Ek Type, an Indian foundry), variable in weight and width, with a
// Devanagari companion for Hindi in transcripts. Condensed widths for times and
// headings, normal width for reading.
// Colour: sage paper, bottle-green ink, jade for what Priya handled, marigold for
// what needs a person.

export const css = `
@font-face { font-family: "Anek"; src: url(/fonts/anek-latin-latin-standard-normal.woff2) format("woff2-variations");
  font-weight: 100 800; font-stretch: 75% 125%; font-display: swap;
  unicode-range: U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+20B9,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD; }
@font-face { font-family: "Anek"; src: url(/fonts/anek-latin-latin-ext-standard-normal.woff2) format("woff2-variations");
  font-weight: 100 800; font-stretch: 75% 125%; font-display: swap;
  unicode-range: U+0100-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,U+0304,U+0308,U+0329,U+1D00-1DBF,U+1E00-1E9F,U+1EF2-1EFF,U+2020,U+20A0-20AB,U+20AD-20C0,U+2113,U+2C60-2C7F,U+A720-A7FF; }
@font-face { font-family: "Anek"; src: url(/fonts/anek-devanagari-devanagari-standard-normal.woff2) format("woff2-variations");
  font-weight: 100 800; font-stretch: 75% 125%; font-display: swap;
  unicode-range: U+0900-097F,U+1CD0-1CF9,U+200C-200D,U+20A8,U+25CC,U+A830-A839,U+A8E0-A8FF; }

@font-face { font-family: "Anek"; src: url(/fonts/anek-bangla-bengali-standard-normal.woff2) format("woff2-variations");
  font-weight: 100 800; font-stretch: 75% 125%; font-display: swap;
  unicode-range: U+0951-0952,U+0964-0965,U+0980-09FE,U+1CD0,U+1CD2,U+1CD5-1CD6,U+1CD8,U+1CE1,U+1CEA,U+1CED,U+1CF2,U+1CF5-1CF7,U+200C-200D,U+25CC,U+A8F1; }

:root {
  --ground: #edf1ee;
  --surface: #ffffff;
  --ink: #17302a;
  --muted: #5b6e67;
  --faint: #8a9a94;
  --rule: #d6dfda;
  --jade: #16775f;
  --jade-ink: #0f5a47;
  --jade-wash: #dcefe7;
  --marigold: #b47806;
  --marigold-wash: #fbefd3;
  --brick: #b23a2e;
  --brick-wash: #f8e1de;
  --slate: #4f6b8a;
  --slate-wash: #e3eaf2;
  --closed: repeating-linear-gradient(135deg, transparent 0 7px, rgba(23,48,42,.05) 7px 8px);
  color-scheme: light;
}
@media (prefers-color-scheme: dark) {
  :root {
    --ground: #101714;
    --surface: #17201c;
    --ink: #e3ece7;
    --muted: #97aaa2;
    --faint: #6d7f78;
    --rule: #26332e;
    --jade: #52c49f;
    --jade-ink: #7fdcbd;
    --jade-wash: #183a2f;
    --marigold: #e8ac3c;
    --marigold-wash: #3a2d12;
    --brick: #ef8a7e;
    --brick-wash: #3d201c;
    --slate: #93b0d0;
    --slate-wash: #1d2a38;
    --closed: repeating-linear-gradient(135deg, transparent 0 7px, rgba(227,236,231,.05) 7px 8px);
    color-scheme: dark;
  }
}

* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0; background: var(--ground); color: var(--ink);
  font-family: "Anek", ui-sans-serif, system-ui, "Segoe UI", sans-serif;
  font-size: 15.5px; line-height: 1.5; font-weight: 420; font-stretch: 100%;
  font-variant-numeric: tabular-nums;
}
a { color: inherit; }
:focus-visible { outline: 2px solid var(--jade); outline-offset: 2px; border-radius: 6px; }
@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation: none !important; transition: none !important; } }

/* ---------- frame ---------- */
.frame { display: grid; grid-template-columns: 236px minmax(0, 1fr); min-height: 100vh; }
.rail {
  position: sticky; top: 0; height: 100vh; padding: 26px 18px 22px;
  display: flex; flex-direction: column; gap: 28px; border-right: 1px solid var(--rule);
}
.mark { text-decoration: none; display: block; }
.mark b { display: block; font-size: 25px; font-weight: 700; font-stretch: 82%; letter-spacing: -0.01em; line-height: 1; }
.mark span { display: block; color: var(--muted); font-size: 14px; margin-top: 6px; }
.nav { display: flex; flex-direction: column; gap: 2px; }
.nav a {
  text-decoration: none; color: var(--muted); padding: 8px 12px; border-radius: 9px;
  font-weight: 520; display: flex; justify-content: space-between; align-items: center;
}
.nav a:hover { color: var(--ink); background: var(--surface); }
.nav a[aria-current="page"] { color: var(--ink); background: var(--surface); box-shadow: inset 3px 0 0 var(--jade); }
.nav .count { font-size: 12.5px; font-weight: 650; color: var(--marigold); background: var(--marigold-wash); border-radius: 99px; padding: 0 8px; }
.presence { margin-top: auto; font-size: 13.5px; color: var(--muted); line-height: 1.4; }
.presence .state { display: flex; align-items: center; gap: 8px; color: var(--ink); font-weight: 560; }
.dot { width: 8px; height: 8px; border-radius: 50%; background: var(--faint); flex: none; }
.dot.on { background: var(--jade); box-shadow: 0 0 0 3px var(--jade-wash); }
.dot.off { background: var(--brick); }
.presence code, .tip code { white-space: nowrap; font-family: inherit; font-weight: 600; color: var(--ink); background: var(--surface); border: 1px solid var(--rule); padding: 0 6px; border-radius: 5px; }
.presence p { margin: 4px 0 0 16px; }

.page { padding: 34px clamp(18px, 4vw, 48px) 64px; max-width: 1120px; width: 100%; }
.footnote { color: var(--faint); font-size: 13px; margin-top: 44px; }

/* ---------- type ---------- */
h1 { font-size: 38px; line-height: 1.05; font-weight: 680; font-stretch: 80%; letter-spacing: -0.015em; margin: 0; }
h2 { font-size: 19px; font-weight: 640; font-stretch: 92%; margin: 0 0 12px; letter-spacing: -0.005em; }
.lede { font-size: 18px; color: var(--muted); margin: 10px 0 0; max-width: 62ch; line-height: 1.45; }
.lede strong { color: var(--ink); font-weight: 600; }
.lede .warn { color: var(--marigold); font-weight: 600; }
.muted { color: var(--muted); }
.small { font-size: 13.5px; }

.head { display: flex; justify-content: space-between; align-items: flex-end; gap: 20px; flex-wrap: wrap; margin-bottom: 30px; }
.head-tools { display: flex; gap: 8px; align-items: center; }

/* ---------- buttons ---------- */
.btn {
  font: inherit; font-weight: 600; font-size: 15px; padding: 9px 18px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--rule); background: var(--surface); color: var(--ink); text-decoration: none;
  display: inline-flex; align-items: center; gap: 8px; line-height: 1.2;
}
.btn:hover:not(:disabled) { border-color: var(--ink); }
.btn:disabled { opacity: .55; cursor: default; }
.btn.primary { background: var(--jade); border-color: var(--jade); color: #fff; }
.btn.primary:hover:not(:disabled) { background: var(--jade-ink); border-color: var(--jade-ink); }
@media (prefers-color-scheme: dark) { .btn.primary { color: #0c1a15; } }
.btn.danger { background: var(--brick); border-color: var(--brick); color: #fff; }
.btn.toggled { background: var(--marigold-wash); border-color: var(--marigold); color: var(--marigold); }
.btn.icon { padding: 8px 11px; }
.stepper { display: inline-flex; border: 1px solid var(--rule); border-radius: 999px; background: var(--surface); overflow: hidden; }
.stepper a { padding: 7px 13px; text-decoration: none; color: var(--muted); font-weight: 560; font-size: 14px; }
.stepper a:hover { color: var(--ink); background: var(--ground); }
.stepper a + a { border-left: 1px solid var(--rule); }

/* ---------- today ---------- */
.today { display: grid; grid-template-columns: minmax(0, 1.55fr) minmax(280px, 1fr); gap: 36px; align-items: start; }
@media (max-width: 1020px) { .today { grid-template-columns: 1fr; } }

/* The day sheet: the clinic's appointment book, drawn to scale. */
.sheet { background: var(--surface); border: 1px solid var(--rule); border-radius: 16px; padding: 18px 18px 18px 0; }
.sheet-head { display: flex; justify-content: space-between; align-items: baseline; padding: 0 0 12px 18px; gap: 12px; flex-wrap: wrap; }
.sheet-head h2 { margin: 0; }
.session { position: relative; margin-left: 74px; border-left: 1px solid var(--rule); }
.tick { position: absolute; left: -74px; width: 62px; text-align: right; transform: translateY(-0.6em);
  font-size: 13.5px; font-stretch: 78%; font-weight: 560; color: var(--faint); }
.tick.hour { color: var(--muted); }
.gridline { position: absolute; left: 0; right: 0; border-top: 1px solid var(--rule); opacity: .55; }
.gridline.half { border-top-style: dashed; opacity: .35; }
.appt {
  position: absolute; left: 10px; right: 0; border-radius: 9px; padding: 6px 12px; overflow: hidden;
  background: var(--jade-wash); border-left: 4px solid var(--jade); text-decoration: none; color: var(--ink);
  display: flex; gap: 10px; align-items: baseline; flex-wrap: wrap; row-gap: 0; line-height: 1.25;
}
a.appt:hover { box-shadow: 0 0 0 1px var(--jade); }
.appt .who { font-weight: 640; }
.appt .what { color: var(--muted); }
.appt .when { margin-left: auto; color: var(--jade-ink); font-weight: 600; font-stretch: 84%; font-size: 14px; }
.appt.short { padding-top: 3px; padding-bottom: 3px; font-size: 14px; }
.free {
  position: absolute; left: 10px; right: 0; border-radius: 9px; border: 1px dashed var(--rule);
  display: flex; align-items: center; padding: 0 12px; color: var(--faint); font-size: 13.5px; background: var(--surface);
}
.now { position: absolute; left: -5px; right: 0; height: 0; border-top: 2px solid var(--brick); z-index: 2; }
.now::before { content: ""; position: absolute; left: 0; top: -6px; width: 10px; height: 10px; border-radius: 50%; background: var(--brick); }
.break {
  margin: 10px 0 10px 74px; padding: 10px 14px; border-radius: 9px; background: var(--closed);
  color: var(--muted); font-size: 14px;
}
.closed-day { margin: 6px 18px 0; padding: 34px 20px; border-radius: 12px; background: var(--closed); text-align: center; color: var(--muted); }
.closed-day b { display: block; color: var(--ink); font-size: 20px; font-stretch: 85%; font-weight: 640; }

/* Side lists */
.side { display: flex; flex-direction: column; gap: 34px; }
.list { list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--rule); }
.list li { border-bottom: 1px solid var(--rule); }
.list a.row, .list .row { display: grid; grid-template-columns: 1fr auto; gap: 2px 12px; padding: 11px 2px; text-decoration: none; }
.list a.row:hover .line { text-decoration: underline; text-underline-offset: 3px; }
.row .line { font-weight: 560; }
.row .meta { color: var(--faint); font-size: 13.5px; text-align: right; white-space: nowrap; }
.row .quote { grid-column: 1 / -1; color: var(--muted); font-size: 14.5px; }
.needs .row { border-left: 3px solid var(--marigold); padding-left: 12px; }
.calm { color: var(--muted); padding: 14px 2px; border-bottom: 1px solid var(--rule); }

.tag { display: inline-flex; align-items: center; gap: 6px; font-size: 13.5px; font-weight: 600; white-space: nowrap; }
.tag::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
.tag.booked, .tag.rescheduled { color: var(--jade); }
.tag.cancelled, .tag.info-only { color: var(--slate); }
.tag.transferred, .tag.no-booking { color: var(--marigold); }
.tag.error { color: var(--brick); }

.speed { margin-top: 10px; color: var(--muted); font-size: 14.5px; }
.speed b { color: var(--ink); font-weight: 620; }

/* ---------- appointments ---------- */
.search {
  font: inherit; font-size: 15px; padding: 9px 14px; border-radius: 999px; border: 1px solid var(--rule);
  background: var(--surface); color: var(--ink); width: min(320px, 100%);
}
.search::placeholder { color: var(--faint); }
.days { display: flex; flex-direction: column; gap: 30px; }
.day h2 { display: flex; align-items: baseline; gap: 10px; }
.day h2 .n { color: var(--faint); font-weight: 500; font-size: 15px; font-stretch: 100%; }
.day .note { color: var(--marigold); font-size: 14px; font-weight: 560; }
.agenda { list-style: none; margin: 0; padding: 0; background: var(--surface); border: 1px solid var(--rule); border-radius: 14px; overflow: hidden; }
.agenda li { display: grid; grid-template-columns: 150px minmax(0, 1.2fr) minmax(0, 1fr) 80px; gap: 14px; padding: 12px 18px; border-bottom: 1px solid var(--rule); align-items: baseline; }
.agenda li:last-child { border-bottom: none; }
.agenda .t { font-weight: 620; font-stretch: 84%; color: var(--jade-ink); }
.agenda .p { font-weight: 560; }
.agenda .ph { color: var(--muted); }
.agenda .src { font-size: 13.5px; color: var(--muted); text-align: right; }
@media (max-width: 720px) {
  .agenda li { grid-template-columns: 92px 1fr; }
  .agenda .ph, .agenda .src { grid-column: 2; text-align: left; }
}
.blank { padding: 40px 20px; text-align: center; color: var(--muted); background: var(--surface); border: 1px dashed var(--rule); border-radius: 14px; }

/* ---------- calls ---------- */
.filters { display: inline-flex; gap: 4px; padding: 4px; background: var(--surface); border: 1px solid var(--rule); border-radius: 999px; flex-wrap: wrap; }
.filters a { text-decoration: none; font-size: 14px; font-weight: 560; padding: 5px 13px; border-radius: 999px; color: var(--muted); }
.filters a:hover { color: var(--ink); }
.filters a[aria-current="true"] { background: var(--ink); color: var(--ground); }
.calls { list-style: none; margin: 18px 0 0; padding: 0; border-top: 1px solid var(--rule); }
.calls li a { display: grid; grid-template-columns: 150px 120px minmax(0, 1fr); gap: 4px 16px; padding: 14px 4px; border-bottom: 1px solid var(--rule); text-decoration: none; align-items: baseline; }
.calls li a:hover { background: var(--surface); }
.calls .when { color: var(--muted); font-size: 14.5px; white-space: nowrap; }
.calls .sum { font-weight: 560; }
.calls .quote { grid-column: 3; color: var(--muted); font-size: 14.5px; }
@media (max-width: 720px) {
  .calls li a { grid-template-columns: 1fr auto; }
  .calls .tag { grid-row: 1; grid-column: 2; }
  .calls .sum, .calls .quote { grid-column: 1 / -1; }
}

/* ---------- one call ---------- */
.back { display: inline-block; margin-bottom: 18px; color: var(--muted); text-decoration: none; font-weight: 560; }
.back:hover { color: var(--ink); }
.callhead h1 { font-size: 32px; max-width: 26ch; }
.callhead .tag { margin-bottom: 10px; }
.convo { display: flex; flex-direction: column; gap: 10px; max-width: 760px; margin-top: 28px; }
.say { max-width: 82%; padding: 10px 15px; border-radius: 16px; white-space: pre-wrap; line-height: 1.45; }
.say .by { display: block; font-size: 12.5px; color: var(--faint); font-weight: 600; margin-bottom: 1px; }
.say.agent { align-self: flex-start; background: var(--surface); border: 1px solid var(--rule); border-bottom-left-radius: 5px; }
.say.caller { align-self: flex-end; background: var(--jade-wash); border-bottom-right-radius: 5px; }
.say.caller .by { color: var(--jade-ink); }
.say.interim { opacity: .6; }
.step { align-self: center; font-size: 13.5px; color: var(--muted); display: flex; align-items: center; gap: 8px; padding: 2px 0; }
.step::before, .step::after { content: ""; width: 26px; border-top: 1px solid var(--rule); }
details.raw { margin-top: 34px; max-width: 760px; }
details.raw summary { cursor: pointer; color: var(--muted); font-weight: 560; }
details.raw pre { font-size: 12.5px; background: var(--surface); border: 1px solid var(--rule); border-radius: 10px; padding: 14px; overflow-x: auto; white-space: pre-wrap; word-break: break-word; }

/* ---------- talk to Priya ---------- */
.callroom { display: grid; grid-template-columns: minmax(280px, 340px) minmax(0, 1fr); gap: 28px; align-items: start; }
@media (max-width: 860px) { .callroom { grid-template-columns: 1fr; } }
.phone { background: var(--surface); border: 1px solid var(--rule); border-radius: 22px; padding: 34px 24px 26px; text-align: center; }
.face {
  width: 112px; height: 112px; margin: 0 auto 16px; border-radius: 50%; display: grid; place-items: center;
  font-size: 50px; font-weight: 700; font-stretch: 80%; color: var(--muted); background: var(--ground);
  border: 2px solid var(--rule); position: relative; transition: border-color .2s, color .2s, background .2s;
}
.face.live { color: var(--jade-ink); background: var(--jade-wash); border-color: var(--jade); }
.face.speaking::after {
  content: ""; position: absolute; inset: -9px; border-radius: 50%; border: 3px solid var(--jade);
  animation: speak 1.2s ease-in-out infinite;
}
@keyframes speak { 0%, 100% { opacity: .25; transform: scale(.97); } 50% { opacity: .9; transform: scale(1.04); } }
.phone .name { font-size: 24px; font-weight: 680; font-stretch: 84%; }
.phone .status { color: var(--muted); min-height: 24px; margin-top: 2px; }
.phone .clock { color: var(--ink); font-weight: 600; margin-left: 6px; }
.bars { display: flex; gap: 4px; justify-content: center; align-items: flex-end; height: 26px; margin: 16px 0 0; }
.bars span { width: 6px; border-radius: 3px; background: var(--jade); transition: height .08s linear; min-height: 4px; }
.bars.muted span { background: var(--faint); }
.actions { display: flex; gap: 10px; justify-content: center; margin-top: 22px; flex-wrap: wrap; }
.tip { font-size: 14px; color: var(--muted); margin: 18px 0 0; line-height: 1.45; }
.tip.bad { color: var(--brick); }
.kbd { font-size: 12.5px; color: var(--faint); margin-top: 14px; }
.transcript { background: var(--surface); border: 1px solid var(--rule); border-radius: 22px; height: 520px; overflow-y: auto; padding: 18px; display: flex; flex-direction: column; gap: 10px; }
.transcript .say { max-width: 86%; }
.transcript.empty { justify-content: center; }
.ideas { max-width: 420px; margin: 0 auto; color: var(--muted); }
.ideas h3 { margin: 0 0 10px; font-size: 16px; font-weight: 620; color: var(--ink); }
.ideas ul { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 8px; }
.ideas li { padding: 9px 14px; border-radius: 12px; background: var(--ground); }

/* ---------- small screens ---------- */
@media (max-width: 860px) {
  .frame { grid-template-columns: 1fr; }
  .rail { position: static; height: auto; flex-direction: row; flex-wrap: wrap; align-items: center; gap: 10px 18px; padding: 14px 16px; border-right: none; border-bottom: 1px solid var(--rule); }
  .mark b { font-size: 22px; }
  .mark span { display: none; }
  .nav { flex-direction: row; overflow-x: auto; gap: 2px; order: 3; width: 100%; }
  .nav a { white-space: nowrap; padding: 6px 11px; gap: 8px; }
  .nav a[aria-current="page"] { box-shadow: inset 0 -2px 0 var(--jade); }
  .presence { margin: 0 0 0 auto; }
  .presence p { display: none; }
  .page { padding-top: 24px; }
  .transcript { height: 420px; }
  .transcript.empty { height: auto; padding: 22px 18px; }
  h1 { font-size: 31px; }
  .lede { font-size: 16.5px; }
}

.frame:has(.embed-root) { grid-template-columns: 1fr; }
.frame:has(.embed-root) .page { padding: 16px 16px 24px; max-width: none; }
.embed-head { display: flex; flex-direction: column; gap: 2px; margin-bottom: 14px; }
.embed-head b { font-size: 17px; font-weight: 650; }
.embed-head span { color: var(--muted, #5b6f68); font-size: 14px; }

.turnstile{min-height:0}

/* ---------- sign-in ---------- */
.frame:has(.signin) { display: block; }
.page:has(.signin) { padding: 0; max-width: none; }
.signin { min-height: 100vh; display: grid; grid-template-columns: minmax(0, 1.25fr) minmax(340px, 1fr); }
.signin-voice { padding: 48px clamp(28px, 6vw, 88px); display: flex; flex-direction: column; gap: 28px; }
.signin-voice .mark b { font-size: 22px; font-weight: 700; font-stretch: 80%; letter-spacing: -.01em; }
.signin-voice .mark span { display: block; color: var(--muted); font-size: 14px; }
.word { margin-top: auto; }
.word-stage { position: relative; height: clamp(120px, 17vw, 220px); }
.word-stage span {
  position: absolute; left: -.04em; bottom: 0; line-height: .95;
  font-size: clamp(104px, 15vw, 196px); font-weight: 640; font-stretch: 78%; letter-spacing: -.02em;
  color: var(--ink); opacity: 0; transform: translateY(.06em); transition: opacity .7s ease, transform .7s ease;
}
.word-stage span[data-on="true"] { opacity: 1; transform: none; }
.word-gloss { color: var(--muted); font-size: 17px; min-height: 1.5em; margin-top: 10px; }
.word-gloss b { color: var(--jade-ink); font-weight: 560; }
.signin-about { max-width: 34rem; font-size: 18px; line-height: 1.55; color: var(--ink); margin: 0; }
.signin-about strong { font-weight: 600; }
.signin-live { display: flex; align-items: center; gap: 10px; color: var(--muted); font-size: 15px; margin-bottom: auto; }
.signin-live i { width: 9px; height: 9px; border-radius: 50%; background: var(--faint); flex: none; }
.signin-live[data-up="true"] i { background: var(--jade); box-shadow: 0 0 0 4px var(--jade-wash); }
.signin-live[data-up="true"] span { color: var(--ink); }
.signin-live[data-up="false"] i { background: var(--brick); }

.signin-panel { background: var(--surface); border-left: 1px solid var(--rule);
  display: flex; flex-direction: column; justify-content: center; padding: 48px clamp(28px, 5vw, 72px); }
.signin-panel h1 { font-size: 30px; font-weight: 650; font-stretch: 85%; margin: 0 0 4px; letter-spacing: -.01em; }
.signin-panel .lede { color: var(--muted); margin: 0 0 28px; }
.login-form { display: flex; flex-direction: column; gap: 10px; max-width: 360px; }
.login-form label { font-weight: 560; }
.pw { display: flex; border: 1px solid var(--rule); border-radius: 10px; background: var(--ground); }
.pw:focus-within { border-color: var(--jade); box-shadow: 0 0 0 3px var(--jade-wash); }
.pw input { flex: 1; min-width: 0; font: inherit; font-size: 17px; padding: 12px 14px; border: 0; background: transparent; color: var(--ink); outline: none; }
.pw button { font: inherit; font-size: 14px; color: var(--muted); background: none; border: 0; padding: 0 14px; cursor: pointer; }
.pw button:hover { color: var(--ink); }
.login-error { color: var(--brick); margin: 2px 0 0; }
.login-form .btn { margin-top: 8px; justify-content: center; padding-block: 12px; font-size: 16px; }
.signin-note { color: var(--faint); font-size: 14px; margin: 28px 0 0; max-width: 360px; }

@media (max-width: 820px) {
  .signin { grid-template-columns: 1fr; }
  .signin-voice { padding: 28px 24px 8px; gap: 18px; }
  .word { margin-top: 12px; }
  .word-stage { height: 100px; }
  .word-stage span { font-size: 88px; }
  .signin-about { font-size: 16px; }
  .signin-live { margin-bottom: 0; }
  .signin-panel { border-left: 0; border-top: 1px solid var(--rule); justify-content: flex-start; padding: 28px 24px 40px; }
}
.signout{margin-top:auto}
.signout button{font:inherit;background:none;border:0;color:var(--muted);cursor:pointer;padding:.4rem 0}
.signout button:hover{color:var(--ink);text-decoration:underline}
.sr-only{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0,0,0,0);white-space:nowrap;border:0}
`;
