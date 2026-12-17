"""The bot server's call guard, and phone numbers kept out of logs."""

import asyncio
import json

from receptionist.guard import CallCounter, CallGuard, mask_phones


def make_guard(monkeypatch, **env):
    for k, v in {"CALLS_PER_IP_PER_HOUR": "2", "MAX_ACTIVE_CALLS": "3", "CALLS_PER_DAY": "100",
                 "TURNSTILE_SECRET": "", **env}.items():
        monkeypatch.setenv(k, v)
    now = [1000.0]
    seen = []

    async def app(scope, receive, send):
        msg = await receive()
        seen.append(msg["body"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    async def verify(token, ip):
        return token == "good"

    return CallGuard(app, clock=lambda: now[0], verify=verify), now, seen


def call(guard, path="/start", body=b"{}", ip="1.2.3.4"):
    sent = []

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(msg):
        sent.append(msg)

    scope = {"type": "http", "method": "POST", "path": path, "client": (ip, 5000), "headers": []}
    asyncio.run(guard(scope, receive, send))
    status = sent[0]["status"]
    return status, (json.loads(sent[1]["body"]) if status != 200 else None)


def test_per_visitor_limit_resets_after_an_hour(monkeypatch):
    g, now, seen = make_guard(monkeypatch)
    assert call(g)[0] == 200 and call(g)[0] == 200
    status, err = call(g)
    assert status == 429 and "Too many calls" in err["error"]
    assert call(g, ip="5.6.7.8")[0] == 200  # someone else is fine
    now[0] += 3601
    assert call(g)[0] == 200
    assert seen[0] == b"{}"  # the body still reaches the runner


def test_too_many_calls_at_once(monkeypatch):
    g, *_ = make_guard(monkeypatch, MAX_ACTIVE_CALLS="1")
    CallCounter.active = 1
    try:
        status, err = call(g)
        assert status == 429 and "other calls" in err["error"]
    finally:
        CallCounter.active = 0


def test_daily_cap(monkeypatch):
    g, *_ = make_guard(monkeypatch, CALLS_PER_IP_PER_HOUR="100", CALLS_PER_DAY="2")
    assert [call(g, ip=f"9.9.9.{i}")[0] for i in range(3)] == [200, 200, 429]


def test_turnstile_token_required_when_configured(monkeypatch):
    g, *_ = make_guard(monkeypatch, TURNSTILE_SECRET="secret")
    assert call(g)[0] == 429
    assert call(g, body=json.dumps({"body": {"turnstile": "bad"}}).encode())[0] == 429
    assert call(g, body=json.dumps({"body": {"turnstile": "good"}}).encode())[0] == 200


def test_other_requests_pass_untouched(monkeypatch):
    g, *_ = make_guard(monkeypatch, CALLS_PER_IP_PER_HOUR="0")
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg):
        sent.append(msg)

    asyncio.run(g({"type": "http", "method": "GET", "path": "/status", "client": ("1.1.1.1", 1), "headers": []},
                  receive, send))
    assert sent[0]["status"] == 200


def test_phone_masking():
    assert mask_phones("phone 9735895530") == "phone 97XXXXX530"
    assert mask_phones("phone 9 7 3 5 8, 9 5 5 3 0") == "phone 9 7 X X X, X X 5 3 0"
    for keep in ["2026-12-14 23:31:28.003", "TTFB: 0.315s", "20261214-232737-d3d326", "1234567890"]:
        assert mask_phones(keep) == keep
