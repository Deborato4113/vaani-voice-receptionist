"""Protects the bot server: anyone who can open the "Call us" widget can start calls, and every
call spends Groq/Sarvam credits. Checked before a call starts (POST /start and /api/offer):

- CALLS_PER_IP_PER_HOUR  (default 6)   calls one visitor can start in an hour
- MAX_ACTIVE_CALLS       (default 3)   calls running at the same time
- CALLS_PER_DAY          (default 150) calls in total per day, to cap spending
- TURNSTILE_SECRET       (optional)    require a Cloudflare Turnstile token (proves a human)
- TRUST_PROXY=1          use X-Forwarded-For (only behind ngrok or another proxy you control)

Pure ASGI middleware, so it can read the request body and still hand it on untouched.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections import defaultdict, deque
from datetime import date

import httpx
from loguru import logger

GUARDED = re.compile(r"^/(start|api/offer)$")


class CallCounter:
    """Calls running right now; run_bot adds and removes itself."""

    active = 0


class CallGuard:
    def __init__(self, app, *, clock=time.time, verify=None):
        self.app = app
        self.clock = clock
        self.per_ip = int(os.getenv("CALLS_PER_IP_PER_HOUR", "6"))
        self.max_active = int(os.getenv("MAX_ACTIVE_CALLS", "3"))
        self.per_day = int(os.getenv("CALLS_PER_DAY", "150"))
        self.turnstile_secret = os.getenv("TURNSTILE_SECRET", "")
        self.trust_proxy = os.getenv("TRUST_PROXY", "") in ("1", "true", "yes")
        self.verify = verify or self._verify_turnstile
        self.recent: dict[str, deque[float]] = defaultdict(deque)
        self.day, self.today = date.today(), 0

    def _ip(self, scope) -> str:
        if self.trust_proxy:
            for k, v in scope.get("headers", []):
                if k == b"x-forwarded-for":
                    return v.decode().split(",")[0].strip()
        client = scope.get("client")
        return client[0] if client else "unknown"

    async def _verify_turnstile(self, token: str, ip: str) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5) as c:
                r = await c.post("https://challenges.cloudflare.com/turnstile/v0/siteverify",
                                 data={"secret": self.turnstile_secret, "response": token, "remoteip": ip})
            return bool(r.json().get("success"))
        except Exception as e:
            logger.warning(f"Turnstile check failed ({e}); refusing the call")
            return False

    async def check(self, ip: str, body: bytes) -> str | None:
        """The reason to refuse this call, or None to let it through."""
        now = self.clock()
        if date.today() != self.day:
            self.day, self.today = date.today(), 0
        if CallCounter.active >= self.max_active:
            return "Priya is on other calls right now. Please try again in a few minutes."
        if self.today >= self.per_day:
            return "Priya has taken all her calls for today. Please call back tomorrow."
        q = self.recent[ip]
        while q and now - q[0] > 3600:
            q.popleft()
        if len(q) >= self.per_ip:
            return "Too many calls from here. Please try again later."
        if self.turnstile_secret:
            try:
                data = json.loads(body or b"{}")
            except ValueError:
                data = {}
            token = (data.get("body") or {}).get("turnstile") or data.get("turnstile") or ""
            if not token or not await self.verify(token, ip):
                return "Please complete the check that you're not a robot, then try again."
        q.append(now)
        self.today += 1
        return None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "POST" or not GUARDED.match(scope.get("path", "")):
            return await self.app(scope, receive, send)
        chunks, more = [], True
        while more:
            msg = await receive()
            chunks.append(msg.get("body", b""))
            more = msg.get("more_body", False)
        body = b"".join(chunks)
        ip = self._ip(scope)
        reason = await self.check(ip, body)
        if reason:
            logger.warning(f"call refused for {ip}: {reason}")
            payload = json.dumps({"error": reason}).encode()
            await send({"type": "http.response.start", "status": 429,
                        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())]})
            await send({"type": "http.response.body", "body": payload})
            return
        sent = False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)


# ---------- phone numbers out of the console log ----------

# 10-digit Indian mobiles, written together or spaced out digit by digit ("9 7 3 5 8, 9 5 5 3 0").
PHONE = re.compile(r"(?<![\d.:/-])[6-9](?:[ ,]{0,2}\d){9}(?![\d:/-])")


def mask_phones(text: str) -> str:
    """9735895530 -> 97XXXXX530: enough to tell calls apart in a log, useless to anyone else."""
    def hide(m: re.Match) -> str:
        out, n = [], 0
        for ch in m.group(0):
            if ch.isdigit():
                out.append("X" if 2 <= n <= 6 else ch)
                n += 1
            else:
                out.append(ch)
        return "".join(out)
    return PHONE.sub(hide, text)
