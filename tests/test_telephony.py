"""Call transfer and caller ID, with a fake Twilio (no network)."""

from datetime import datetime
from pathlib import Path

import httpx

from receptionist.booking import Business
from receptionist.prompt import build_system_prompt
from receptionist.telephony import e164, transfer_call, transfer_twiml
from sim.scenarios import TZ

BIZ = Business.load(Path(__file__).resolve().parents[1] / "business.json")


def test_numbers_are_normalised():
    assert e164("98765 43210") == "+919876543210"
    assert e164("919876543210") == "+919876543210"
    assert e164("+14155550100") == "+14155550100"


def test_transfer_posts_dial_twiml():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"sid": "CA1"})

    ok = transfer_call("CA123", "9876543210", account_sid="AC1", auth_token="t", caller_id="+15550001111",
                       http=httpx.Client(transport=httpx.MockTransport(handler)))
    assert ok and seen[0].url.path.endswith("/Calls/CA123.json")
    assert "%3CDial" in seen[0].content.decode() and "%2B919876543210" in seen[0].content.decode()
    assert transfer_twiml("9876543210") == "<Response><Dial>+919876543210</Dial></Response>"


def test_transfer_failure_is_reported_not_raised():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404, text="no such call")))
    assert transfer_call("CA404", "9876543210", account_sid="AC1", auth_token="t", http=client) is False
    assert transfer_call("", "9876543210", account_sid="AC1", auth_token="t") is False


def test_caller_id_goes_into_prompt():
    p = build_system_prompt(BIZ, datetime(2026, 12, 14, 11, tzinfo=TZ), "english", "9876543210")
    assert "Caller ID: 98765 43210" in p
    assert "Caller ID" not in build_system_prompt(BIZ, datetime(2026, 12, 14, 11, tzinfo=TZ), "english")
