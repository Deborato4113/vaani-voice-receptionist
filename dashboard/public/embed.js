/*
 * Vaani "Call us" widget. Add one line to any website:
 *   <script src="https://YOUR-DASHBOARD/embed.js" defer></script>
 * Optional: data-label="Call us" data-position="left"
 */
(function () {
  var me = document.currentScript;
  var origin = new URL(me.src).origin;
  var label = me.getAttribute("data-label") || "Talk to our receptionist";
  var left = me.getAttribute("data-position") === "left";
  var side = left ? "left" : "right";

  var style = document.createElement("style");
  style.textContent =
    ".vaani-btn{position:fixed;bottom:20px;" + side + ":20px;z-index:2147483000;display:flex;align-items:center;gap:10px;" +
    "padding:14px 20px;border:0;border-radius:999px;background:#16775f;color:#fff;font:600 15px system-ui,sans-serif;" +
    "cursor:pointer;box-shadow:0 6px 24px rgba(23,48,42,.28)}" +
    ".vaani-btn:hover{background:#125f4c}.vaani-btn:focus-visible{outline:3px solid #f2b84b;outline-offset:3px}" +
    ".vaani-panel{position:fixed;bottom:84px;" + side + ":20px;z-index:2147483000;width:min(380px,calc(100vw - 24px));" +
    "height:min(640px,calc(100vh - 110px));border:1px solid rgba(23,48,42,.18);border-radius:16px;overflow:hidden;" +
    "background:#edf1ee;box-shadow:0 12px 40px rgba(23,48,42,.3);display:none}" +
    ".vaani-panel.open{display:block}.vaani-panel iframe{width:100%;height:100%;border:0}";
  document.head.appendChild(style);

  var panel = document.createElement("div");
  panel.className = "vaani-panel";
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-label", label);

  var btn = document.createElement("button");
  btn.className = "vaani-btn";
  btn.type = "button";
  btn.setAttribute("aria-expanded", "false");
  btn.innerHTML = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 ' +
    '19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8.1 9.9a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z"/></svg><span></span>';
  btn.lastChild.textContent = label;

  var frame = null;
  function toggle() {
    var open = !panel.classList.contains("open");
    if (open && !frame) {
      // Loaded on first click, so the page stays light and the mic is only asked for when needed.
      frame = document.createElement("iframe");
      frame.src = origin + "/embed";
      frame.title = label;
      frame.allow = "microphone";
      panel.appendChild(frame);
    }
    panel.classList.toggle("open", open);
    btn.setAttribute("aria-expanded", String(open));
    if (!open && frame) { // closing hangs up
      frame.remove();
      frame = null;
    }
  }
  btn.addEventListener("click", toggle);
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && panel.classList.contains("open")) toggle();
  });
  document.body.appendChild(panel);
  document.body.appendChild(btn);
})();
