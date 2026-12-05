"""Phone channel endpoints (K15): Twilio voice webhook (TwiML) and the media-stream WebSocket.

Off unless PHONE_PROVIDER=twilio. The webhook checks Twilio's signature (X-Twilio-Signature,
HMAC-SHA1 with the auth token) and answers with <Connect><Stream>; the stream carries a token
derived from the call id, which the WebSocket checks before serving the call.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Annotated
from urllib.parse import parse_qsl
from xml.sax.saxutils import escape, quoteattr

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket
from fastapi.responses import Response

from kaam_saathi.api.deps import get_services
from kaam_saathi.api.live_ws import new_session_id
from kaam_saathi.guards import client_key
from kaam_saathi.phone.session import run_call
from kaam_saathi.phone.telephony import TwilioMediaStream
from kaam_saathi.services import Services

router = APIRouter(tags=["phone"])
ServicesDep = Annotated[Services, Depends(get_services)]

NO_KEY = (
    "Namaste. This is the Kaam-Saathi demo line. Phone calls need a Gemini key, which is not "
    "set on this server. Please use the Kaam-Saathi web app. Thank you."
)
AFTER_STREAM = (
    "Thank you for calling Kaam-Saathi. If the call ended early, the line may be busy: please "
    "try again in a few minutes."
)


def twilio_signature(token: str, url: str, params: dict[str, str]) -> str:
    """Twilio's request signature: base64(HMAC-SHA1(token, url + sorted key+value pairs))."""
    data = url + "".join(k + params[k] for k in sorted(params))
    digest = hmac.new(token.encode(), data.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def stream_token(token: str, call_sid: str) -> str:
    return hmac.new(token.encode(), f"stream:{call_sid}".encode(), hashlib.sha256).hexdigest()[:32]


def _public_base(request: Request, configured: str) -> str:
    if configured:
        return configured.rstrip("/")
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    return f"{proto}://{host}"


def _twiml(body: str) -> Response:
    xml = f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>'
    return Response(xml, media_type="application/xml")


@router.post("/phone/twilio/voice")
async def twilio_voice(request: Request, services: ServicesDep) -> Response:
    s = services.settings
    if s.phone_provider != "twilio":
        raise HTTPException(404, "phone channel not enabled")
    if not s.twilio_auth_token:
        raise HTTPException(503, "TWILIO_AUTH_TOKEN is not set")
    params = dict(parse_qsl((await request.body()).decode("utf-8", "replace")))
    base = _public_base(request, s.phone_public_url)
    expected = twilio_signature(s.twilio_auth_token, f"{base}{request.url.path}", params)
    if not hmac.compare_digest(expected, request.headers.get("x-twilio-signature", "")):
        raise HTTPException(403, "bad Twilio signature")
    say = '<Say voice="Polly.Aditi" language="en-IN">{}</Say>'
    if not s.gemini_key_set:
        return _twiml(say.format(escape(NO_KEY)) + "<Hangup/>")
    call_sid = params.get("CallSid", "")
    ws_url = base.replace("https://", "wss://").replace("http://", "ws://") + "/ws/phone/twilio"
    caller = client_key(params.get("From") or call_sid)  # never the raw number
    body = (
        f"<Connect><Stream url={quoteattr(ws_url)}>"
        f'<Parameter name="token" value="{stream_token(s.twilio_auth_token, call_sid)}"/>'
        f'<Parameter name="caller" value="{caller}"/>'
        "</Stream></Connect>" + say.format(escape(AFTER_STREAM))
    )
    return _twiml(body)


class _Replay:
    """The WebSocket with the `start` frame (read while checking the token) put back first."""

    def __init__(self, ws: WebSocket, first: str) -> None:
        self.ws = ws
        self.first: str | None = first

    async def receive_text(self) -> str:
        if self.first is not None:
            text, self.first = self.first, None
            return text
        return await self.ws.receive_text()

    async def send_text(self, data: str) -> None:
        await self.ws.send_text(data)

    async def close(self, code: int = 1000) -> None:
        await self.ws.close(code)


@router.websocket("/ws/phone/twilio")
async def twilio_stream(ws: WebSocket) -> None:
    services: Services = ws.app.state.services
    s = services.settings
    await ws.accept()
    if s.phone_provider != "twilio" or not s.twilio_auth_token:
        await ws.close(code=1008)
        return
    # Read up to the `start` frame and check the token Twilio passes back from the TwiML.
    start_text = ""
    for _ in range(5):
        text = await ws.receive_text()
        if json.loads(text).get("event") == "start":
            start_text = text
            break
    if not start_text:
        await ws.close(code=1008)
        return
    start = json.loads(start_text).get("start") or {}
    token = (start.get("customParameters") or {}).get("token", "")
    if not hmac.compare_digest(token, stream_token(s.twilio_auth_token, start.get("callSid", ""))):
        await ws.close(code=1008)
        return
    transport = TwilioMediaStream(_Replay(ws, start_text))
    await run_call(services, transport, new_session_id(), s.phone_default_language)
