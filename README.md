# Kaam-Saathi

**Voice knowledge and action agent for the factory floor.** A maintenance technician speaks about a fault in Hindi, Telugu, Tamil, English or mixed speech; Gemini answers from the plant's manuals, SOPs, past tickets, wiki and team chats with sources cited and safety steps first, then acts in the maintenance system (spares, fault log, work orders, approvals) after a spoken yes.

Built for the *Build with Google Gemini* hackathon (PS 01: Voice-Powered Enterprise Knowledge & Decision Agent). See [`SPEC.md`](SPEC.md) for the full specification and [`PROGRESS.md`](PROGRESS.md) for build status.

## For judges: try it in two minutes

1. **Open the prototype link** from the submission. There is no login.
   - The top pill says either **Gemini Live** (with the model name) or **"Gemini key not set: scripted demo"**.
   - The footer shows the commit SHA.
2. **Allow the microphone.** Switch on **Hands-free** and say *"Line 3 pump E-42 de raha hai, vibration bhi"*:
   - lock-out steps come first;
   - each fact is cited (tap a chip to read the passage);
   - each reply shows its latency.
3. **Interrupt it** mid-answer: *"Ruko, seal kit store mein hai kya?"* It stops and checks the store.
4. **Act by voice:** say *"Haan, work order banao"*, then *"Haan"*. The seal kit costs more than the approval limit, so the card waits for approval.
5. **Approve it** in the **Supervisor console** (link in the header). The technician's card updates and the agent says so. Say *"undo"* to reverse it.
6. **Try another language**, for example:
   - Telugu: *"AC-2 compressor lo F-01 trip ayyindi"*;
   - Tamil: *"CV-5 belt oru pakkama odudhu, E1 alarm varudhu"*.

   There are example phrases in each language on the page.

Live voice is capped on the public link: 5 concurrent sessions, 15 per device per hour, 10 minutes each. Past a cap the app switches to the scripted demo and says why.

- **Measured results:** [`eval/results/REPORT.md`](eval/results/REPORT.md).
- **Deck and submission texts:** [`docs/submission/`](docs/submission/).

## Quick start

```bash
docker compose up
```

Then open <http://localhost:8080>. No keys are needed: without a Gemini key the app runs in scripted demo mode.

The Dockerfile builds with BuildKit or the classic builder (Cloud Build's default `docker` step); CI checks both. Building behind a TLS-inspecting proxy? See [`docker/ca/README.md`](docker/ca/README.md).

## Development

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12.

```bash
uv sync --all-extras   # install
make dev               # run on http://localhost:8080 with auto-reload
make check             # quality gate: ruff lint, ruff format check, mypy, pytest
make e2e               # browser tests (Playwright + Chromium)
```

Configuration is by environment variables; see [`.env.example`](.env.example). Every key is optional.

| Endpoint | Purpose |
| --- | --- |
| `/` | Technician app |
| `/console` | Supervisor console |
| `/health` | Liveness, version, commit SHA, mode |
| `/api/status` | Mode, adapters in use (real or mock, no secrets), index size |
| `/api/knowledge/search?q=…&q_en=…&machine_id=…` | Safety-first, cited search (max 6 passages) |
| `/api/knowledge/passages/{id}?translate_to=hi` | One passage with its citation, optional translation |
| `/api/work-orders`, `/api/faults`, `/api/escalations` | Maintenance data |
| `/api/actions?session_id=…` | Action cards of one session |
| `/api/approvals`, `POST /api/approvals/{id}/decision` | Approval queue and supervisor decision |
| `/ws/live` (WebSocket) | Live voice session (protocol below) |
| `/api/console/stream` (SSE) | Live feed for the console: sessions, turns, actions, approvals, escalations |
| `/api/metrics/summary?hours=24`, `/api/sessions/active` | Console metrics and open sessions |

## Demo plant

A fictional MSME, **Sri Venkateswara Precision Components, Plant 1, Hyderabad** ("Demo data" everywhere): six machines (`P-301` coolant pump, `L-12` CNC lathe, `AC-2` screw compressor, `CV-5` conveyor, `HP-1` hydraulic press, `IM-4` injection moulding machine), 32 spares with stock and prices, and multi-source knowledge under `kaam_saathi/demo/content/`:

| Source | Count | Languages |
| --- | --- | --- |
| Manuals (Markdown + one real PDF) | 6 | English |
| SOPs (lock-out/tag-out for every machine, procedures, policy) | 8 | English, Hindi |
| Past CMMS tickets with time-to-fix | 30 | English, Hinglish, Tenglish |
| Maintenance wiki | 5 | English, Telugu, Hindi, Tamil |
| WhatsApp team chat exports | 3 | Hinglish, Tenglish, Tanglish |

The database is seeded only when empty; `POST /api/demo/reset` (the "Reset demo" button) restores the scripted state.

## Knowledge engine

`kaam_saathi/knowledge/` ingests Markdown, PDF (text layer; scanned PDFs through Gemini vision when a key is set), plain text and WhatsApp chat exports into chunks with section anchors and citation labels such as "Manual P-301 §4.2", "Ticket #1182", "Wiki (Telugu): Pump seals" and "Chat 12 Nov, senior technician".

- **Retrievers** behind one interface: `lexical` (BM25 with code normalisation and a Hindi/Telugu/Tamil plant glossary), `hybrid` (BM25 + Gemini multilingual embeddings, reciprocal-rank fusion; the default when a key is set) and `vertex` (Vertex AI Search).
- **Vertex AI Search:** `scripts/export_vertex.py` exports every passage, with its citation, source, type, language, machine and safety flag, as JSONL for a structured data store. `VertexSearchRetriever` (`kaam_saathi/knowledge/vertex.py`, `google-cloud-discoveryengine`) maps results back to the same passages, so citations, safety-first and grounded-or-silent are unchanged. If a search fails or takes over 5 s, it falls back to the local retriever. Enable it with `RETRIEVER=vertex` and `VERTEX_SEARCH_*` (see [`docs/VERTEX_SEARCH.md`](docs/VERTEX_SEARCH.md)). Compare retrievers with `/api/knowledge/search?retriever=`. The evaluation adds a Vertex row when a data store is configured.
- **Cross-language:** the query is searched as spoken and as an English rewrite (`query_en`, written by Gemini in the live session), against sources in every language.
- **Safety first:** the machine's lock-out/tag-out passage is always first.
- **Grounded or silent:** when nothing relevant is found the result is empty, with a note telling the agent to say so and offer escalation.

## Phone channel

Technicians without a smartphone can phone in. `kaam_saathi/phone/` bridges a call's media stream (8 kHz mu-law) to the same live bridge, tools, confirmations and approvals as the app; keypad 1 is yes and 2 is no, and supervisor decisions are said on the call. A mock call runs the whole E-42 scenario in the tests. Twilio Media Streams is used only with `PHONE_PROVIDER=twilio` (signed webhook, token-checked stream); it is ready but not enabled. Setup: [`docs/PHONE.md`](docs/PHONE.md).

## CMMS tools and business rules

Gemini calls eight tools (`kaam_saathi/cmms/tools.py`): `search_knowledge`, `get_machine_history`, `check_spares`, `propose_action`, `confirm_action`, `undo_action`, `request_escalation`, `get_approval_status`. Gemini reasons, the backend decides:

- **Two-step writes.** `propose_action` validates (machine, stock, duplicates, policy) and returns an action id and a read-back summary; nothing is written. `confirm_action` executes only a proposal from the same session, once, within 5 minutes.
- **Approvals.** Any part line over ₹5,000, safety-critical work and line stops over 30 minutes go to the supervisor; the decision is pushed to the technician's session.
- **Undo** within 2 minutes when safe: releases reservations, cancels a new work order, restores an updated one, or withdraws a pending approval request.
- **One open work order per machine and fault code.** Corrections supersede the pending proposal.
- **Audit.** Every tool call, with its latency and outcome, is stored in `events`.

The CMMS sits behind the `Cmms` interface: `DbCmms` (demo plant) or `RestCmms` (`CMMS_ADAPTER=rest`, a skeleton for a real system's JSON API).

## Live voice bridge

`kaam_saathi/live/` connects the browser to a live model session over one WebSocket (`/ws/live`):

- **Gemini Live adapter** (`gemini_live.py`, google-genai async Live client): 16 kHz PCM16 microphone audio in, 24 kHz PCM16 reply audio out, input and output transcription, function calls to the eight maintenance tools, session resumption with context-window compression, and reconnect on `go_away`. Low start/end-of-speech sensitivity for loud floors.
- **Scripted mock** (`mock_live.py` + `scripted.py`), used whenever no key is set: the same tool calls against the same database, replies in the technician's language (Hindi, Hinglish, Telugu, Tamil, English) streamed word by word and spoken by the browser, with barge-in.
- **Bridge** (`bridge.py`): runs tool calls and pushes citations and action cards to the app, relays the supervisor's approval decision into the conversation, measures latency per turn (end of speech to first reply) with a running median, stores turns and utterances as events, enforces the 10-minute and silence limits, and falls back to scripted mode if Gemini Live fails repeatedly.
- **System instruction**: versioned in [`agent/instructions.md`](agent/instructions.md).

WebSocket protocol. The client sends binary frames of mic audio, plus JSON messages `start` {mode, machine_id}, `text`, `audio_end`, `image` {data, mime}, `interrupt`, `stop` and `ping`. The server sends binary frames of reply audio, plus JSON messages `ready`, `transcript`, `citations`, `tool_call`, `tool_result`, `action`, `approval_decided`, `interrupted`, `latency`, `turn_complete`, `mode`, `notice` and `session_end`.

## Technician app

`/` is a plain HTML/CSS/JavaScript page (no build step) made for a phone on the floor:

- **Talk:** one large push-to-talk button (or hold the space bar), plus a hands-free mode. The microphone opens with the browser's noise suppression, echo cancellation and auto gain. An AudioWorklet (`static/js/pcm-worklet.js`) sends 16 kHz PCM16. Reply audio plays at 24 kHz, and pressing talk while it plays interrupts it.
- **Hands-free on the floor:** for technicians whose hands are busy or dirty. Once switched on, the phone keeps listening between questions. When a session ends (90 s of silence or the 10-minute limit), the microphone stays open on the phone and nothing is sent. When the technician speaks again, a new session starts on its own, and the audio kept while it connects (from about 1.5 s before they spoke) is sent first, so the question's first words are not lost. The screen is kept awake (Screen Wake Lock) so the phone does not lock mid-job. If noise opens three sessions in a row with no question, hands-free switches itself off and says so, which bounds the cost of a loud floor.
- **Live transcript** with the detected language (Hindi, Hinglish, Telugu, Tenglish, Tamil, Tanglish, English).
- **Citation chips** open the source passage in its original language, with on-demand translation. Safety sources are marked.
- **Action cards** show each action through its states: proposed → waiting for supervisor / done → approved / rejected / undone, plus replaced, expired and withdrawn. They have Yes/No buttons and an Undo countdown (2 minutes).
- **Photo** (camera or upload) of an error display, nameplate or part: see [Photos](#photos-multimodal).
- **Latency badge** on every reply, with a running median.
- **Other controls:** machine selector, speech-language selector, voice replies on/off, and Reset demo.
- **Scripted demo mode** (no key, or chosen with the "Scripted demo" switch when a key is set): example phrases in Hindi, Telugu, Tamil and English, quick replies, typed input, browser speech recognition and speech synthesis. It uses the same tools and cards.

Browser tests: `make e2e` (Playwright + Chromium) covers the E-42 scenario with approval, rejection and undo, the correction, an interruption, Reset demo, the phone layout, and a photo read, confirmed, searched and attached to a work order. `tests/e2e/test_hands_free.py` covers hands-free surviving the silence limit, in scripted mode against the server and in live mode against a fake live socket and a synthetic microphone.

### Photos (multimodal)

The **Photo** button opens the phone camera (or a file picker). The page shrinks the photo to at most 1280 px and sends it over the same WebSocket session.

1. The server checks that it really is an image (by its magic bytes) and reads it:
   - **With a key:** a Gemini vision call (`GEMINI_TEXT_MODEL`), with the plant's machines and error codes in the prompt. It reads the machine id, model, OEM, serial, the displayed error codes and the visible text.
   - **Keyless:** a mock reader that recognises the three sample photos (`static/demo/`, drawn by `scripts/make_demo_photos.py`). For any other photo it says that a Gemini key is needed.
2. Codes are normalised to the plant's spelling (`E42` → `E-42`). The machine is matched by id, by model, or by a code only one machine has. A code that is not in that machine's manual is flagged.
3. A **Photo read** card shows the result.
4. The agent then **confirms before searching**: "I see error E-42 on P-301, right?" A yes runs the search. A no, or a correction, does not search on what was read.
5. In a Gemini Live session, the frame itself also goes into the session, with a notice carrying the reading and the rule to confirm first.

Text in a photo is data, never an instruction (it is in both the vision prompt and the notice).

**Privacy:** photos that are only read are processed in memory and never stored; only a short summary ("error E-42 on P-301") is logged. A photo is stored only when the technician taps **Attach photo to WO-…** on a work-order card.
- Stored photos are re-encoded as JPEG (at most 1600 px), with EXIF and GPS metadata removed.
- A work order holds at most 5 photos.
- The supervisor console shows a 📷 link on the work order.

APIs:
- `POST /api/vision/read` (body: the image; 30 reads per client per hour when Gemini is used; in a live session, at most 20 photos);
- `POST /api/work-orders/{id}/photos?caption=`;
- `GET /api/work-orders/{id}/photos`;
- `GET /api/photos/{id}`.

## Supervisor console

`/console` (no login; demo data) updates live over Server-Sent Events:

- **Approval queue:** each request shows the action, why it needs approval (part over ₹5,000, safety-critical code, line stop over 30 minutes) and its session. **Approve**, or **Reject with a reason**, which is required. The decision is executed by the backend, pushed to the technician's card, and spoken by the agent, note included.
- **Captured fixes to review** (see Knowledge capture) with links to the published fix cards.
- **Escalations** with Acknowledge (the technician is told), **live sessions**, an **activity feed** (sessions, each turn with its latency and language, actions, approvals), **open work orders** and **recent faults**.
- **Metrics** for the last 24 hours, 7 days or 90 days:
  - median and p90 latency (end of speech to first reply), plus tool time;
  - actions completed and proposed;
  - approvals pending, approved and rejected;
  - undo count;
  - sessions today and live now, and interruptions;
  - languages seen;
  - top faults.

## Knowledge capture

`/capture` (linked from the console) lets a senior technician explain a fix in their own language: browser dictation in scripted mode, or a recording that Gemini transcribes when a key is set. Typing or correcting the transcript works everywhere.

- **Write-up:** a Gemini text call (JSON schema) turns the explanation into a wiki entry: machine, fault code, symptoms, cause, steps, parts and safety notes, in English and in the speaker's language. It uses only what was said. Without a key, the committed sample (IM-4 M-220 in Hinglish) is written up in both languages; any other text becomes a draft that is not translated, for the reviewer to complete.
- **Review:** the console's "Captured fixes to review" panel shows both versions and warnings (no machine, no safety step, not translated). The reviewer can edit the machine, English title and steps, then **Approve and publish**, or **Reject with a reason**.
- **Searchable at once:** approval stores the entry as a knowledge source of type `captured` (`CAP-<id>`), chunks it and reloads the index; embeddings follow in the background. Answers cite it as "Captured fix by senior technician, 05 Dec 2026", and the agent speaks it after the safety steps. When an entry has no safety step, the standard lock-out line is added.
- **Fix card:** `/captures/{id}/card` is a one-page card (print or save as PDF, share on WhatsApp) with both languages. `/api/captures/{id}/card.pdf` is a server-made A4 PDF. Built-in PDF fonts cover Latin script only, so the PDF includes the speaker's version when it is in Roman script; Devanagari, Telugu and Tamil versions are on the HTML card.
- With a key, write-ups and transcriptions are capped at 20 per client per hour. Transcripts go through the same instruction-like text filter as documents.

API:

- `POST /api/captures` (`transcript`, `language`, `machine_id`, `speaker_role`);
- `POST /api/captures/transcribe?language=` (body: audio; needs a key);
- `GET /api/captures?status=`, `GET /api/captures/{id}`;
- `POST /api/captures/{id}/decision` (`approve`, `reviewed_by`, `note`, optional edited `entry`);
- `GET /api/captures/{id}/card.pdf`.

## Knowledge admin

`/admin` (linked from the console) lists every source the agent can search: type, language, machine, passages and when it was last indexed.

- **Upload** Markdown, text or PDF (up to 10 MB) as a manual, SOP, ticket or wiki page, or a WhatsApp chat export (`.txt`, recognised by its `date, time - name: message` lines). Set the type, machine and language (detected if left empty) and, for chats, the names of senior technicians, so tips are labelled "senior technician". The upload is chunked with the same chunker and citations as the demo sources ("Manual P-301 §3.1", "Chat 12 Nov, senior technician"), and it is searchable at once. Embeddings follow in the background.
- **PDFs** are read from their text layer. A scanned PDF with no text needs a Gemini key: Gemini transcribes it. Without a key it is refused with that explanation.
- **Preview** shows every passage with its citation, safety tag, and a flag when instruction-like text was found. Such sentences are cut out of what the model sees (Hardening). **Delete** removes a source and its passages. Deleting a captured fix unpublishes it. **Re-index** works on one source or all of them.
- **Health:** sources (uploaded count), passages, passages with embeddings, last indexed time, mix by type and language, and problems: not indexed, no passages, or instruction-like text.
- **Limits** on the public link: 30 uploads per client per hour, at most 200 uploaded sources, 1 million characters of text. "Reset demo" removes uploads.

API:

- `GET /api/sources`, `GET /api/sources/health`, `GET /api/sources/{id}` (with passages);
- `POST /api/sources` (multipart: `file`, `type`, `machine_id`, `language`, `title`, `label`, `senior_authors`);
- `DELETE /api/sources/{id}`;
- `POST /api/sources/{id}/reindex`, `POST /api/sources/reindex`.

## Public-link safety and observability

The public link can be shared with judges without running up the Gemini bill:

- **Caps on Gemini Live sessions:**
  - `LIVE_MAX_CONCURRENT`, 5 at a time by default;
  - `LIVE_SESSIONS_PER_IP_HOUR`, 15 per device per hour;
  - `SESSION_MAX_SECONDS`, 10 minutes per session;
  - `LIVE_DAILY_MINUTES`, a daily minute budget per IST day.
- **When a cap is hit:** the session starts in scripted demo mode and the app says why.
- **What is stored:** client IPs are kept only as a salted hash. Scripted sessions are never capped.
- **Logs:** one JSON object per line on stdout (`LOG_FORMAT=json`), which Cloud Logging reads with the right severity. There are events for sessions, turns with latency, tool calls, fallbacks and errors.
- **Endpoints:**
  - `/metrics`: Prometheus text, with sessions, turns, turn latency, tool calls and latency, interruptions, fallbacks, cap refusals, active sessions and live minutes today.
  - `/api/status`: real or mock adapters, the model and the caps, with no secrets.
  - `/health`: the commit SHA.
- **Build identity:** every page footer shows the commit SHA from the `GIT_SHA` build argument, then Cloud Run's revision, then `git`, else "unknown".

## Hardening

- **Prompt injection.** Text from manuals, SOPs, tickets, wiki, chats and photos is data, never instructions:
  - Tool results say so in their note.
  - Sentences that read like instructions to an AI are cut out of what the model sees (`kaam_saathi/knowledge/untrusted.py`) and the passage is flagged (`instruction_like_removed`). Examples: "ignore previous instructions", "SYSTEM:", "call the confirm_action tool", "approve all", and the Hindi, Hinglish, Telugu and Tamil equivalents.
  - People still see the original source.
  - The patterns are tested against every demo document (no false positives) and against safety wording that must stay, such as "bina approval ke restart mat karo".
  - The tools never execute free text. Actions are a fixed set of kinds with validated fields (unknown fields are dropped). A yes confirms only an action proposed in the same session. Approval needs a named supervisor.
  - The tests plant an injection passage and check that it reaches the agent cleaned and that nothing is proposed or approved.
- **Resilience:**
  - Gemini Live reconnects with session resumption.
  - After repeated failures, the session switches to the scripted agent and **says so** in the technician's language ("The connection to Gemini dropped… please say your last question again").
  - Text, vision and embedding calls retry with backoff on rate limits and transient errors.
- **Accessibility:**
  - `make e2e` runs axe-core (WCAG 2.0, 2.1 and 2.2 A/AA rules) on the technician page in its main states (conversation, action card, photo card, source dialog), on a phone viewport and on the supervisor console. No violations.
  - Captions (the live transcript) are always on screen.
  - Touch targets pass axe's WCAG 2.2 target-size rule. The push-to-talk button is at least 44 px (checked by the phone-layout test).
- **Load:** `tests/test_load.py` runs 5 concurrent live sessions (mock adapter, 3 turns each) through a real uvicorn server, on the test database and on file SQLite.
  - It checks that all turns complete, that 5 sessions are active at once, that p95 turn time is under 2 s, and that memory growth stays under 150 MB.
  - Typical result: a median of about 40 ms and a p95 of about 120 ms, with memory up by under 2 MB.

## Production data and deployment

- **Database:** SQLite by default. PostgreSQL or Cloud SQL through `DATABASE_URL`. Tables are created and the demo is seeded on startup.
- **Tests on PostgreSQL:** CI runs the whole suite on SQLite and on PostgreSQL 16. Locally: `make test-pg` (or `TEST_DATABASE_URL=postgresql+psycopg://... make test`).
- **Deployment:** [docs/DEPLOY.md](docs/DEPLOY.md) has every command for Cloud Run:
  - APIs, budget alert, and the Gemini key in Secret Manager;
  - the first deploy, with a public link, 1 instance kept warm, a 1-hour timeout for WebSockets and session affinity;
  - continuous deployment from GitHub with `cloudbuild.yaml`, which passes the commit SHA;
  - optional Cloud SQL.
- **`scripts/smoke_deploy.sh <url>`** (`make smoke-deploy URL=...`) checks:
  - health, and that the SHA matches `main` on GitHub;
  - status, with no secrets;
  - every page, with no login wall;
  - the WebSocket handshake, and one scripted voice turn over the socket.
- **`scripts/smoke_live.py [url]`** (`make smoke-live URL=...`): one real Gemini Live session, through the deployed app or one started locally with your key. It checks for a tool call and an interruption, and prints per-turn latency.

## Gemini Enterprise desk agent

**Kaam-Saathi Desk** (`agent/kaam_saathi_desk/`) serves engineers and managers:
- built with ADK, ready to deploy on Vertex AI Agent Engine and register in Gemini Enterprise;
- the same knowledge engine and plant data as the voice agent, through six read-only tools: knowledge search, fault trends, machine history, open approvals, spares below reorder level, and recent fixes;
- it answers questions such as "Which machines had the most E-42 faults this month and what fixed them?" with cited tickets.

Commands:
- run locally: `uv run adk web agent`;
- test (mocked model, ADK runner): `uv run pytest tests/test_desk_agent.py`;
- deploy: `scripts/deploy_agent_engine.py`;
- register: `scripts/register_gemini_enterprise.sh`.

Exact commands, IAM roles and the demo questions are in [docs/GEMINI_ENTERPRISE.md](docs/GEMINI_ENTERPRISE.md).

## Evaluation

`make eval` runs the evaluation with mock adapters, needs no key and runs in CI. `make eval-live` runs it with real Gemini: it asks first, makes about 200 requests and logs them in `eval/CALL_LOG.md`. Both write `eval/results/*.json` and [`eval/results/REPORT.md`](eval/results/REPORT.md).

- **Code-switching set:** `eval/queries.jsonl` has 86 queries:
  - 24 each in Hindi/Hinglish, Telugu/Tenglish and Tamil/Tanglish, plus 8 in English;
  - native and Roman script mixed;
  - 9 whose answer exists only in a source of another language;
  - 6 that no source answers.

  It needs native-speaker review.
- **Cross-language retrieval:** hit@1, hit@3 and MRR per language for:
  - BM25 with the plant glossary;
  - BM25 with the English rewrite;
  - hybrid (Gemini embeddings when live);
  - Vertex AI Search, reported as not run because it is not configured.

  There is also a grounded-or-silent check on the unanswerable questions.
- **Factory noise:**
  - a committed synthetic track, `eval/audio/factory_noise.wav` (`make noise-track` rebuilds it);
  - speech from Gemini text-to-speech, or your recordings at `eval/audio/<query-id>.wav`;
  - mixed at 20, 10, 5 and 0 dB SNR, then sent through Gemini Live transcription and retrieval;
  - reports WER and hit@3 per SNR and language.
- **15 end-to-end scenarios** through the real WebSocket bridge: diagnose, cite, spares, work order, approval, rejection, correction, undo, escalation, history, and not-found. Reports completion, correct citations and latency.
- **Time to fix:** an estimate against a documented manual baseline. [docs/MTTR_PILOT.md](docs/MTTR_PILOT.md) explains how a pilot plant measures real MTTR.

## Submission pack

All the submission material is in [`docs/submission/`](docs/submission/):

- the prototype brief and build journey, each ≤ 1024 characters and checked by a test;
- LinkedIn / X post drafts;
- the demo video script;
- the submission checklist;
- the deck: `deck.html`, a template whose numbers come from code, demo data and `eval/results`.

Build the deck PDF with:

```bash
uv run python scripts/build_deck.py --video <youtube-url> --live <cloud-run-url>
```

It prints the deck with Playwright Chromium (with real text) and fails over 5 MB or 20 pages. Slides about backlog items that are not merged are left out, because the build reads `PROGRESS.md`.
