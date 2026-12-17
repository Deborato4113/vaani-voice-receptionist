"""Real phone calls: forwarding a live call to staff, through Twilio's REST API.

When the agent calls transfer_to_human during a phone call, the call is
redirected to TRANSFER_NUMBER (a staff mobile). Twilio stops streaming to the
bot and dials that number, so the caller is connected to a person.

Needs TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN (the same ones used for SMS).
In the browser there is no phone line, so nothing is forwarded.
"""

from __future__ import annotations

import os
from xml.sax.saxutils import escape

from loguru import logger


def e164(number: str) -> str:
    """'9876543210' -> '+919876543210'; numbers that already start with + are kept."""
    digits = "".join(ch for ch in number if ch.isdigit() or ch == "+")
    if digits.startswith("+"):
        return digits
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    return f"+91{digits[-10:]}"


def transfer_twiml(to_number: str, caller_id: str | None = None, message: str | None = None) -> str:
    say = f"<Say>{escape(message)}</Say>" if message else ""
    attr = f' callerId="{escape(caller_id)}"' if caller_id else ""
    return f"<Response>{say}<Dial{attr}>{escape(e164(to_number))}</Dial></Response>"


def transfer_call(call_sid: str, to_number: str, *, account_sid: str | None = None, auth_token: str | None = None,
                  caller_id: str | None = None, http=None) -> bool:
    """Redirect a live Twilio call to another number. Returns True if Twilio accepted it."""
    import httpx

    sid = account_sid or os.getenv("TWILIO_ACCOUNT_SID", "")
    token = auth_token or os.getenv("TWILIO_AUTH_TOKEN", "")
    if not (sid and token and call_sid and to_number):
        logger.warning("Transfer skipped: need TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, a call id and TRANSFER_NUMBER")
        return False
    client = http or httpx.Client(timeout=10)
    url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls/{call_sid}.json"
    try:
        r = client.post(url, data={"Twiml": transfer_twiml(to_number, caller_id)}, auth=(sid, token))
    except Exception as e:
        logger.warning(f"Transfer failed: {e!r}")
        return False
    if r.status_code >= 300:
        logger.warning(f"Transfer failed: HTTP {r.status_code} {r.text[:200]}")
        return False
    logger.info(f"Call {call_sid} transferred to {e164(to_number)}")
    return True
