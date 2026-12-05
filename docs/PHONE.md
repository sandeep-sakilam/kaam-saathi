# Phone channel (K15)

Technicians without a smartphone can phone Kaam-Saathi from any handset. A call is one live
session: the same Gemini Live bridge, the same tools, the same read-back-and-confirm rule and
the same supervisor approvals as the web app.

**Status: built and tested with a mock call; ready, not enabled.** No real phone number is
configured and the build never placed or received a real call.

## How it works

```
caller ──PSTN──> Twilio number ──webhook──> POST /phone/twilio/voice   (TwiML <Connect><Stream>)
                       │
                       └──WebSocket (Media Streams)──> /ws/phone/twilio
                                mu-law 8 kHz, 20 ms frames
                                        │  kaam_saathi/phone/audio.py
                                        ▼
                                PCM16 16 kHz ──> LiveBridge (channel "phone") ──> Gemini Live
                                PCM16 24 kHz <──           agent audio
                                        │
                                mu-law 8 kHz ──> back to the caller
```

- `kaam_saathi/phone/audio.py`: G.711 mu-law encode/decode and resampling (numpy; `audioop`
  is gone from Python 3.13).
- `kaam_saathi/phone/telephony.py`: `CallTransport` interface; `MockCall` (tests: the caller
  "speaks" text and presses keys, the agent's replies are recorded) and `TwilioMediaStream`
  (`connected`, `start`, `media`, `dtmf`, `stop` in; `media` and `clear` out).
- `kaam_saathi/phone/session.py`: `run_call` serves a call through `LiveBridge`. The system
  instruction gets a phone note: short replies, sources said aloud ("manual section 4.1
  says"), action ids read back slowly. Keypad **1 = yes, 2 = no**. When the caller talks over
  the agent, the buffered audio is cleared (barge-in). Supervisor decisions arrive as notices
  and are said on the call at once.
- `kaam_saathi/api/phone.py`: the voice webhook and the media-stream WebSocket.

## Safety of the public endpoints

- Off unless `PHONE_PROVIDER=twilio`: the webhook answers 404 and the WebSocket closes.
- Every webhook request must carry a valid `X-Twilio-Signature` (HMAC-SHA1 of the URL and
  form fields with `TWILIO_AUTH_TOKEN`); otherwise 403.
- The TwiML passes the stream a token derived from the call id; the WebSocket closes unless
  it matches, so nobody can open a stream without a real call.
- The caller's number is hashed before it is used (rate limits, logs); it is never stored.
- The same caps as the web app apply (concurrent sessions, per-caller sessions per hour,
  session length, daily budget). A refused call hears "the line may be busy, try again".
- Without `GEMINI_API_KEY` the webhook says the demo line needs a key and hangs up.

## Owner setup (when you choose to enable it)

These steps cost money and connect a real number; the build did not run them.

1. Create a Twilio account and buy a voice-capable number (India numbers need the regulatory
   bundle Twilio asks for; any country's number works for a demo).
2. Store the auth token (Twilio Console → Account → API keys & tokens → Auth Token) in
   Secret Manager and give it to the Cloud Run service:

   ```bash
   printf '%s' "$TWILIO_AUTH_TOKEN" | gcloud secrets create twilio-auth-token --data-file=-
   ```

   ```bash
   gcloud run services update kaam-saathi --region asia-south1 \
     --update-secrets TWILIO_AUTH_TOKEN=twilio-auth-token:latest \
     --update-env-vars PHONE_PROVIDER=twilio,PHONE_PUBLIC_URL=https://YOUR-SERVICE-URL
   ```

3. In the Twilio Console, open the number → Voice configuration → "A call comes in":
   Webhook, `https://YOUR-SERVICE-URL/phone/twilio/voice`, HTTP POST.
4. Call the number. Say "Line 3 pump E-42 de raha hai" and follow the same demo script as the
   web app; press 1 to confirm the work order.

`PHONE_PUBLIC_URL` must be exactly the URL Twilio calls (it is part of the signature). Cloud
Run keeps WebSockets open for the request timeout; the deploy in `docs/DEPLOY.md` sets `--timeout=3600`, longer than
the 10-minute session cap.

## Costs

Twilio charges per month for the number and per minute for inbound calls and Media Streams;
Gemini Live is charged per audio token as for the web app. Check current prices on the
Twilio and Gemini pricing pages before enabling it. The session caps bound the Gemini side.

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `PHONE_PROVIDER` | empty (off) | `twilio` turns on the webhook and media stream |
| `TWILIO_AUTH_TOKEN` | empty | checks webhook signatures and signs the stream token (secret) |
| `PHONE_PUBLIC_URL` | request host | the public https URL Twilio calls |
| `PHONE_DEFAULT_LANGUAGE` | `hi-en` | greeting language until the caller speaks |

## Tests

`tests/test_phone.py`: mu-law and resampling, the mock call through the whole E-42 scenario
(acceptance 14: greeting, safety-first diagnosis with sources, spares, work order read back,
keypad 1 to confirm, supervisor approval announced on the call), a keyless real call hanging
up, Twilio frame parsing and playback framing, webhook signature checks and TwiML, and the
stream token check.
