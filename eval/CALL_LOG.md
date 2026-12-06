# Real Gemini call log

Every real Gemini request made from build sessions (budget: 400 in total). `make eval-live` appends its own rows.

| Date | Purpose | Requests |
| --- | --- | --- |
| 2026-12-05 | Build sessions so far: no working Gemini key in the session, so all adapters were built and tested with mocks | 0 |
| 2026-12-06 | First live checks on the Cloud Run link (smoke_live, startup embeddings, search retries): every request refused with 402 "prepayment credits are depleted"; live work stopped until credits are added | ~30 (all refused) |
