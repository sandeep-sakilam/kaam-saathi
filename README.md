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
