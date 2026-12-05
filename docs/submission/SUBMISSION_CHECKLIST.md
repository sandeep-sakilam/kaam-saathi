# Submission checklist

The deadline is **6 Dec 2026, 11:59 PM IST**. Work through this in order.

## Before filling the form

1. **Deploy** from the latest `main` by following `docs/DEPLOY.md`. Note the Cloud Run URL.
2. **Smoke test** the deployment:
   - `scripts/smoke_deploy.sh <url>` must print `SMOKE DEPLOY: PASS`;
   - `uv run python scripts/smoke_live.py <url>` must print `SMOKE LIVE: PASS`.
3. **Live evaluation:** run `make eval-live` (it asks first, makes about 200 requests and logs them to `eval/CALL_LOG.md`). Commit `eval/results/` and the call log.
4. **Record the demo video** by following `DEMO_SCRIPT.md`, and upload it to YouTube as public or unlisted.
5. **Rebuild the deck with the links:** `uv run python scripts/build_deck.py --video <youtube-url> --live <cloud-run-url>`. Check that the PDF is at most 5 MB and has real text you can select.
6. **Publish the posts** from `POSTS.md` on LinkedIn and X, then put their links into `BUILD_JOURNEY.txt`.

## Form fields

| Field | Where it comes from | Limit |
| --- | --- | --- |
| Problem statement | PS 01: Voice-Powered Enterprise Knowledge & Decision Agent | |
| Prototype brief | `docs/submission/PROTOTYPE_BRIEF.txt` | ≤ 1024 characters (checked by a test) |
| Working prototype link | The Cloud Run URL from step 1 | Must open with no login |
| GitHub repository | https://github.com/sandeep-sakilam/kaam-saathi | Public |
| Demo video | The YouTube link from step 4 | 1–2 minutes, public or unlisted |
| Build journey | `docs/submission/BUILD_JOURNEY.txt`, with the post links filled in | ≤ 1024 characters, including the links (count again after pasting) |
| LinkedIn / X post links | The posts from step 6 | Tag Google Cloud, YourStory, Hack2skill and #BuildwithGemini |
| Prototype deck | `docs/submission/Kaam-Saathi-Prototype-Deck.pdf` | PDF, ≤ 5 MB |

## Three-link check (in a private or incognito window, signed out)

- [ ] The **prototype** link opens the technician app with no login. The top pill shows the Gemini Live model, and the footer shows the commit SHA that matches `main`.
- [ ] The **repository** link opens the public repo. The README starts with the judge quickstart.
- [ ] The **video** link plays without signing in, and runs 1:00–2:00.

From a terminal:

```bash
curl -sI <cloud-run-url> | head -1          # HTTP/2 200
curl -sI https://github.com/sandeep-sakilam/kaam-saathi | head -1
curl -s "https://www.youtube.com/oembed?url=<youtube-url>&format=json" | head -c 200   # title JSON = playable
```

## Claims check

- The deck and texts mention only what is merged and working.
- Gemini Enterprise wording stays at "built with ADK, deployed on Vertex AI Agent Engine, ready to register in Gemini Enterprise" until registration is confirmed. After that, rebuild the deck with `GE_REGISTERED_CONFIRMED=1`.
- Before you say "deployed on Vertex AI Agent Engine", run `scripts/deploy_agent_engine.py` and check the agent with `--ask` (see `docs/GEMINI_ENTERPRISE.md`). If you do not deploy it, change that phrase in `PROTOTYPE_BRIEF.txt`, `POSTS.md` and the deck to "built with ADK, ready to deploy on Vertex AI Agent Engine".
- Mock evaluation numbers are never presented as Gemini results.
