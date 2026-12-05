# Demo video script (target 1:45–1:55)

The video must show all six required elements. Each is marked **[R1]–[R6]** where it happens:

- **[R1]** a live voice interaction with natural turn-taking;
- **[R2]** at least one interruption;
- **[R3]** a language other than English, or code-switched speech, with realistic background noise;
- **[R4]** a grounded response;
- **[R5]** at least one real backend action;
- **[R6]** visible response latency.

## Set-up (on screen)

- **Phone:** the technician app on the public Cloud Run link, in **live** mode. The top pill shows the Gemini Live model name, not "scripted demo".
- **Laptop:** the supervisor console (`/console`), visible on the second half of the screen or as a cut.
- **Noise:** a second device about 1 m from the phone plays `eval/audio/factory_noise.wav` on loop. Set the volume so the hum and impacts are clearly audible in the recording but you can still talk over them, about 5–10 dB below your voice.

## Script

| Time | On screen | You say (exactly) | What must be visible |
| --- | --- | --- | --- |
| 0:00–0:07 | Title card: "Kaam-Saathi: voice agent for the factory floor" | (voice-over) "A maintenance technician, a loud floor, and a pump alarm." | |
| 0:07–0:12 | Start the noise. Tap **Hands-free** on the phone. | | The noise is audible **[R3]** |
| 0:12–0:30 | Technician app | **"Line 3 pump E-42 de raha hai, vibration bhi."** | The agent replies in Hinglish. Lock-out steps come first, then the cause with citation chips (Manual P-301, Ticket #1182) **[R1] [R3] [R4]**. The latency badge appears on the reply **[R6]** |
| 0:30–0:38 | While the agent is still talking | **"Ruko, seal kit store mein hai kya?"** | The agent stops mid-sentence (the reply is tagged as interrupted), then checks spares: the seal kit is in Store B at ₹6,200 **[R2]** |
| 0:38–0:52 | Technician app | **"Haan, work order banao."** … then **"Haan."** | The agent reads the work order back and says it needs supervisor approval. The card shows "waiting for approval" **[R5]** |
| 0:52–1:08 | Cut to the console | Click **Approve** and type the note "Go ahead, check alignment too" | The approval card disappears. On the phone the card turns approved with a WO number, and the agent says it was approved, note included **[R5]** |
| 1:08–1:28 | Technician app, a new question in Telugu | **"AC-2 compressor lo F-01 trip ayyindi, temperature ekkuva undi."** | The reply is in Telugu, with citations: Manual AC-2, the ticket and the team's chat tip about cleaning the cooler fins from the inside **[R1] [R3] [R4] [R6]** |
| 1:28–1:40 | Console metrics panel | (voice-over) "Every answer is cited, every action read back and approved, and every turn timed." | Median and p90 latency, actions and approvals **[R6]** |
| 1:40–1:52 | End card | (voice-over) "Kaam-Saathi. Built with the Gemini Live API on Google Cloud." | Repository and prototype links |

Tamil alternative for the 1:08 line: **"CV-5 belt oru pakkama odudhu, E1 alarm varudhu."** It cites the Tamil wiki on belt tracking.

### Optional swaps (keep the total at 1:45–1:55)

- **Photo (10 s), instead of part of the 1:28–1:40 metrics shot:**
  1. Tap **Photo** and photograph the P-301 error display, or tap the "P-301 error display" sample chip.
  2. The **Photo read** card shows E-42 and P-301, and the agent asks "I see error E-42 on P-301, right?" before it searches.
  3. Say **"Haan."**
- **Gemini Enterprise (10 s), only if the desk agent is deployed:** cut to Gemini Enterprise, or `adk web`, and ask "Which machines had the most E-42 faults this month and what fixed them?" The answer cites the same tickets. See `docs/GEMINI_ENTERPRISE.md`.

## Pre-recording checklist

- [ ] The Cloud Run service is deployed from the latest `main`, and `scripts/smoke_deploy.sh <url>` passes.
- [ ] `uv run python scripts/smoke_live.py <url>` passes, so Gemini Live works through the deployed app.
- [ ] The phone app shows **live** mode with the model name. Microphone permission is granted. Volume is up.
- [ ] Press **Reset demo** before each take, so the work-order number and stock start fresh.
- [ ] The console is open in another window. Store the supervisor name once ("Anitha Rao").
- [ ] The noise device is ready, with `factory_noise.wav` on loop.
- [ ] Do one rehearsal take. Check that the interruption stops the reply and the latency badge is readable.
- [ ] Screen recording captures both the app audio (the agent's voice) and the microphone. On Android, use "Media and microphone".
- [ ] Final cut is 1:45–1:55 and uploaded to YouTube as **public or unlisted**. Open the link in a private window to check it plays.
- [ ] Rebuild the deck with the links: `uv run python scripts/build_deck.py --video <youtube> --live <cloud-run-url>`.

Fallback: if Gemini Live is unavailable during recording, the app falls back to the scripted demo, which speaks through the browser. The video must show Gemini Live, so re-record once live works. `/api/status` and the top pill say which mode is active.
