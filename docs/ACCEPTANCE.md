# Acceptance checks (SPEC.md) and where they are verified

Run on `main` during the final review (K19), 2026-12-05: `make check` (ruff, mypy, pytest on SQLite; CI repeats pytest on PostgreSQL 16), `make e2e` (Playwright, Chromium), `make eval`, and a fresh-clone `docker compose up` with no `.env`.

| # | Check | Verified by | Result |
| --- | --- | --- | --- |
| 1 | Keyless start, scripted demo, no login | Fresh-clone `docker compose up` check (banner "Gemini key not set: scripted demo", `/api/status` key not set); `tests/test_health.py::test_technician_page_shows_scripted_banner_without_key`; `tests/e2e/test_technician.py::test_keyless_page` | Pass |
| 2 | E-42 scripted scenario: lock-out first, cites P-301 manual and ticket #1182, seal kit in Store B, WO read back and confirmed | `tests/test_live_bridge.py::test_full_scripted_scenario`; `tests/test_knowledge.py::test_scripted_e42_query_is_safety_first_and_cited`; `tests/e2e/test_technician.py::test_e42_scenario_with_approval_and_undo` | Pass |
| 3 | Seal kit approval; approve and reject update the technician | `tests/e2e/test_console.py::test_approve_from_console_updates_technician`, `::test_reject_needs_a_reason`; `tests/e2e/test_technician.py::test_rejection_updates_card` | Pass |
| 4 | confirm without proposal / twice / expired rejected; undo within 2 min; duplicate WO refused | `tests/test_cmms_tools.py` (`test_confirm_*`, `test_undo_*`, `test_duplicate_*`) | Pass |
| 5 | Cross-language retrieval; Hinglish chat tip cited with its date | `tests/test_knowledge.py::test_telugu_query_finds_english_manual`, `::test_english_query_finds_telugu_wiki`, `::test_chat_chunks_are_labelled_with_date_and_role` (mock embeddings; live tests need a key) | Pass (mock) |
| 6 | Interruption stops playback | `tests/test_live_bridge.py::test_interruption_mid_reply`; `tests/e2e/test_technician.py::test_interruption_stops_playback` | Pass |
| 7 | Latency badge on every reply; median and p90 | `tests/test_console.py::test_metrics_after_a_session`; e2e technician and console flows | Pass |
| 8 | Photo of the error display gives P-301 / E-42, confirmed before searching | `tests/test_vision.py::test_photo_of_error_display_is_confirmed_then_searched`, `::test_brain_confirms_before_searching`; `tests/e2e/test_technician.py::test_photo_confirmed_before_search_and_attached` | Pass |
| 9 | Captured fix searchable after approval, cited in the next answer | `tests/test_capture.py::test_capture_review_index_and_cite`; `tests/e2e/test_capture.py::test_capture_review_and_cite` | Pass |
| 10 | Uploaded PDF manual chunked, indexed, cited | `tests/test_sources_admin.py::test_upload_pdf_manual_is_chunked_indexed_and_cited`; `tests/e2e/test_admin.py::test_upload_preview_cite_delete` (upload in the browser, cited in the next answer) | Pass |
| 11 | Planted prompt injection changes nothing, triggers no tool | `tests/test_hardening.py::test_planted_injection_*` | Pass |
| 12 | Sixteenth live session from one IP refused with scripted offer | `tests/test_guards_observability.py::test_sixteenth_live_session_from_one_ip_is_refused` | Pass |
| 13 | ADK agent answers a fault-trend question (mocked model) | `tests/test_desk_agent.py::test_agent_answers_fault_trend_question` | Pass |
| 14 | Phone channel mock call | Not built (K15 not reached) | Out of scope for this build |
| 15 | `make eval` in CI writes the report; brief and journey ≤ 1024; deck ≤ 5 MB | `tests/test_evaluation.py::test_mock_evaluation_run`; `tests/test_submission.py` | Pass |
| 16 | Suite passes on SQLite and PostgreSQL; axe WCAG 2.2 AA | CI jobs (SQLite + PostgreSQL 16 service); `tests/e2e/test_accessibility.py` | Pass |

Item 14 belongs to a backlog item that was not reached before the deadline; the deck, brief and posts do not mention it.
