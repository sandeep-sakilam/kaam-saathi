# Kaam-Saathi

**Voice knowledge and action agent for the factory floor.** A maintenance technician speaks about a fault in Hindi, Telugu, Tamil, English or mixed speech; Gemini answers from the plant's manuals, SOPs, past tickets, wiki and team chats with sources cited and safety steps first, then acts in the maintenance system (spares, fault log, work orders, approvals) after a spoken yes.

Built for the *Build with Google Gemini* hackathon (PS 01: Voice-Powered Enterprise Knowledge & Decision Agent). See [`SPEC.md`](SPEC.md) for the full specification and [`PROGRESS.md`](PROGRESS.md) for build status.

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
| `/health` | Liveness, version, commit SHA, mode |
| `/api/status` | Mode, adapters in use (real or mock, no secrets), index size |
| `/api/knowledge/search?q=…&q_en=…&machine_id=…` | Safety-first, cited search (max 6 passages) |
| `/api/knowledge/passages/{id}?translate_to=hi` | One passage with its citation, optional translation |
| `/api/work-orders`, `/api/faults`, `/api/escalations` | Maintenance data |
| `/api/actions?session_id=…` | Action cards of one session |
| `/api/approvals`, `POST /api/approvals/{id}/decision` | Approval queue and supervisor decision |
| `/ws/live` (WebSocket) | Live voice session (protocol below) |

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

- **Retrievers** behind one interface: `lexical` (BM25 with code normalisation and a Hindi/Telugu/Tamil plant glossary), `hybrid` (BM25 + Gemini multilingual embeddings, reciprocal-rank fusion; the default when a key is set) and `vertex` (Vertex AI Search, K13).
- **Cross-language:** the query is searched as spoken and as an English rewrite (`query_en`, written by Gemini in the live session), against sources in every language.
- **Safety first:** the machine's lock-out/tag-out passage is always first.
- **Grounded or silent:** when nothing relevant is found the result is empty, with a note telling the agent to say so and offer escalation.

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

