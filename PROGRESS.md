# Progress

**Current:** K15 merged; every backlog item is done. The phone channel is ready, not enabled (`docs/PHONE.md`). Vertex AI Search, Agent Engine deployment and Gemini Enterprise registration are scripted for the owner to run (`docs/VERTEX_SEARCH.md`, `docs/GEMINI_ENTERPRISE.md`). Live evaluation is ready for `make eval-live` with a key.

## Priority and deadline (owner update, 5 Dec 2026)

- Submission closes **6 Dec 2026, 11:59 PM IST**; a finished, deployable `main` is needed by **6 Dec 2026, 12:00 PM IST** (deploy, video, submit).
- Remaining work order: K08 → K12 → K17 → K18 → K09 → K14 → K16 → K19, then K10, K11, K13, K15 only if time remains. (K06 and K07 are merged; K07 was already complete on its branch when the order changed.)
- Items not reached are not mentioned in the deck or texts.
- K14 targets real Gemini Enterprise registration (app "Kaam-Saathi Desk", location global, project gen-lang-client-0059985826). Sandeep runs the deploy and registration scripts. Until he confirms it works, texts say "built with ADK, deployed on Vertex AI Agent Engine, ready to register in Gemini Enterprise".

## Backlog

- [x] K01 Foundation (feat/k01-foundation)
- [x] K02 Demo plant and multi-source knowledge (feat/k02-demo-plant)
- [x] K03 Knowledge engine (feat/k03-knowledge-engine)
- [x] K04 CMMS tools and business rules (feat/k04-cmms-tools)
- [x] K05 Gemini Live bridge (feat/k05-live-bridge)
- [x] K06 Technician app (feat/k06-technician-app)
- [x] K07 Supervisor console (feat/k07-supervisor-console)
- [x] K08 Public-link safety, build identity and observability (feat/k08-guards-observability)
- [x] K09 Multimodal (feat/k09-multimodal)
- [x] K10 Knowledge capture (feat/k10-knowledge-capture)
- [x] K11 Knowledge admin (feat/k11-knowledge-admin)
- [x] K12 Production data and deployment (feat/k12-deploy)
- [x] K13 Vertex AI Search adapter (feat/k13-vertex-search)
- [x] K14 Gemini Enterprise agent (feat/k14-gemini-enterprise)
- [x] K15 Phone channel (feat/k15-phone-channel)
- [x] K16 Hardening (feat/k16-hardening)
- [x] K17 Evaluation (feat/k17-evaluation)
- [x] K18 Submission pack (feat/k18-submission-pack)
- [x] K19 Final review: acceptance map in `docs/ACCEPTANCE.md`, eval and deck refreshed, submission texts updated, fresh-clone check

## After the backlog

- [x] Reset demo after a photo is attached (fix, sandeep-sakilam/kaam-saathi#25)
- [x] Hands-free keeps listening between sessions and keeps the screen awake (feat/hands-free-resume)
- [x] Search keeps answering when Gemini credits run out (fix, sandeep-sakilam/kaam-saathi#27)
- [x] Optional Gemini through Vertex AI, billed to the Cloud Billing account (feat/gemini-on-vertex)
