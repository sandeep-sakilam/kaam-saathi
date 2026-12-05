# Working rules for Kaam-Saathi

`SPEC.md` is the single source of truth. Read `CLAUDE.md`, `SPEC.md` and `PROGRESS.md` at the start of every session, check for open branches and PRs, finish and merge anything in progress, then take the next unchecked backlog item.

## Git workflow (every functionality)

1. Start from an up-to-date `main`; create one feature branch (`feat/kNN-name`) for **one** functionality only.
2. Implement it with its tests on that branch. Nothing else goes on it.
3. Run the quality gate (`make check`, plus `make e2e` for touched user flows), then open a PR to `main` (use `gh api repos/sandeep-sakilam/kaam-saathi/pulls`; `gh pr` is blocked) describing what changed and how it was tested.
4. Merge locally: `git checkout main && git merge --no-ff <branch>`, then `git push origin main`. Delete the local branch.
5. Only then start the next functionality. **At most one open feature branch at any time.**

## Commit identity

- Author and committer on every commit, including merges: `Sandeep Sakilam <sakilamsandeep@gmail.com>`.
- Check: `git log --format='%an <%ae> | %cn <%ce>' main..HEAD`.
- No commit title or message, PR title or PR description may mention the coding assistant used to write the code: no co-author trailers, no "Generated with" lines, no session links. Check before every push: `git log --format='%B' main..HEAD | grep -i claude` must print nothing.

## Non-negotiables

- **Keyless start is sacred.** After every merge, a fresh clone with no `.env` must start with `docker compose up` and open the technician app in scripted demo mode with the banner "Gemini key not set: scripted demo". Anything that breaks this is not done.
- **Outside services never block the build.** Gemini, Vertex AI Search, Agent Engine, the CMMS and telephony sit behind interfaces with a mock and a real adapter chosen by environment variables. Tests always use mocks. Model names and endpoints live in environment variables.
- **Real-call budget.** At most 400 real Gemini requests from build sessions in total, each logged in `eval/CALL_LOG.md` (date, purpose, count). Stop live work on quota or billing errors and log it.
- **Secrets.** Never print, store or commit a key. Every variable is in `.env.example` with a comment saying where to get it. All keys are optional for startup.
- **Don't stop to ask.** When unclear, choose the option most consistent with the design principles, add one line to `DECISIONS.md` (date, question, choice, reason), and continue. Stop only before irreversible actions outside the repo (deploying, buying, contacting real people).

## Definition of done

Code and tests; `make check` (ruff lint, ruff format check, mypy, pytest) passes; `make e2e` (Playwright) for touched flows; docs updated; `PROGRESS.md` ticked in the same PR; PR opened, merged locally into `main`, pushed, local branch deleted. `main` is deployable after every merge.

## Environment notes (cloud build session)

- Docker is installed but not running: start `dockerd` when needed. PostgreSQL 16: `service postgresql start`.
- Chromium is under `/opt/pw-browsers`. Never run `playwright install`.
- Keep long commands under 10 minutes or run them in the background.
