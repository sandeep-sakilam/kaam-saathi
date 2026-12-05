# Kaam-Saathi

**Voice knowledge and action agent for the factory floor.** A maintenance technician speaks about a fault in Hindi, Telugu, Tamil, English or mixed speech; Gemini answers from the plant's manuals, SOPs, past tickets, wiki and team chats with sources cited and safety steps first, then acts in the maintenance system (spares, fault log, work orders, approvals) after a spoken yes.

Built for the *Build with Google Gemini* hackathon (PS 01: Voice-Powered Enterprise Knowledge & Decision Agent). See [`SPEC.md`](SPEC.md) for the full specification and [`PROGRESS.md`](PROGRESS.md) for build status.

## Quick start

```bash
docker compose up
```

Then open <http://localhost:8080>. No keys are needed: without a Gemini key the app runs in scripted demo mode.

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
