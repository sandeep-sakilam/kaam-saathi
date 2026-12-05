# Decision log

One line per decision: date | question | choice | reason.

- 2026-12-05 | The session proxy has no Gemini key saved (placeholder `GEMINI_API_KEY` is rejected) and the credential form cannot send a key in `x-goog-api-key` | Build and test with mock adapters; real-call scripts (`scripts/smoke_live.py`, `make eval-live`) are left for Sandeep to run with his key | Spec rule 5: outside services never block the build.
- 2026-12-05 | Python package layout | Application code in `kaam_saathi/`, ADK agent in `agent/`, tests in `tests/`, dependencies managed with uv (`uv.lock` committed) | One importable package keeps the API, the ADK agent and the evaluation on the same tools.
- 2026-12-05 | Docker builds behind the session's TLS-inspecting proxy | Optional BuildKit secret `ca` (`docker build --secret id=ca,src=<bundle>`), unused by normal builds | Keeps the production Dockerfile unchanged for Cloud Build and `docker compose up`.
- 2026-12-05 | Pages: static SPA or server templates | Jinja2 templates for page shells (banner and commit SHA rendered server-side) plus plain JS modules, no build step | The banner and footer work even before JS loads; satisfies "no build step".
