# Decision log

One line per decision: date | question | choice | reason.

- 2026-12-05 | The session proxy has no Gemini key saved (placeholder `GEMINI_API_KEY` is rejected) and the credential form cannot send a key in `x-goog-api-key` | Build and test with mock adapters; real-call scripts (`scripts/smoke_live.py`, `make eval-live`) are left for Sandeep to run with his key | Spec rule 5: outside services never block the build.
- 2026-12-05 | Python package layout | Application code in `kaam_saathi/`, ADK agent in `agent/`, tests in `tests/`, dependencies managed with uv (`uv.lock` committed) | One importable package keeps the API, the ADK agent and the evaluation on the same tools.
- 2026-12-05 | Docker builds behind the session's TLS-inspecting proxy | Optional BuildKit secret `ca` (`docker build --secret id=ca,src=<bundle>`), unused by normal builds | Keeps the production Dockerfile unchanged for Cloud Build and `docker compose up`.
- 2026-12-05 | Pages: static SPA or server templates | Jinja2 templates for page shells (banner and commit SHA rendered server-side) plus plain JS modules, no build step | The banner and footer work even before JS loads; satisfies "no build step".
- 2026-12-05 | Demo plant OEMs and models | All OEMs, models, people and isolator ids are invented (e.g. "Deccan Pumps Ltd") | Avoid implying real brands; everything is labelled "Demo data".
- 2026-12-05 | How past tickets are stored | Each CMMS ticket is its own knowledge source (`TICKET-<n>`, cited "Ticket #<n>") and also a closed work order with time-to-fix | Precise citations and real machine history from one export.
- 2026-12-05 | Cross-language test facts | A few facts exist only in one non-English source (Telugu wiki: seal-face cleaning; Hindi wiki: valve V-7; Tamil wiki: quarter-turn tracking; Tenglish chat: fin-cleaning direction; Hindi SOP: accumulator valve V-3) | Lets the evaluation prove cross-language retrieval instead of matching an English duplicate.
- 2026-12-05 | PDF manual | The conveyor manual (CV-5) ships only as a generated PDF (`scripts/make_demo_pdf.py`, fpdf2, dev dependency) with a JSON sidecar for metadata | Exercises real PDF ingestion; the PDF is committed so runtime needs no generator.
- 2026-12-05 | "Reset demo" scope | Clears actions, approvals, escalations, captured fixes, work orders, faults and uploaded sources, then re-seeds; keeps sessions and events | Restores the scripted state while metrics history survives.
