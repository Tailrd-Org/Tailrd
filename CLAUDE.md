# Tailrd

Tailrd helps students in Canada and the US find and apply to internships, co-ops and new-grad jobs. This repository holds all of it: the website and API (www.tailrd.ca), the Chrome extension that fills in applications, the scrapers that keep the job feed fresh, and the match engine that scores fit. The repository is public: never commit secrets, `.env` files, real user data or real résumés.

## Layout

| Path | What it is |
|---|---|
| `backend/` | FastAPI + SQLAlchemy API (`backend/main.py`), tests in `backend/tests/` |
| `backend/ingest/` | Scraper v2: the runner (`python -m backend.ingest.run`) and one adapter per job platform |
| `api/index.py` | Vercel's entry point; it mounts `backend.main:app` |
| `frontend/` | React + Vite + TypeScript website |
| `chrome-extension/` | The extension ("Tailrd: Job Application Assistant"), TypeScript bundled by esbuild |
| `match-engine/` | Deterministic résumé-to-job fit scoring, with its own package and venv. Read `match-engine/CLAUDE.md` before changing it |
| `scripts/` | The scrapers `scrape-jobs.yml` runs (`scrape_jobspy.py`, `scrape_linkedin.py`) and tools such as `ats_detect.py` |
| `docs/` | Design docs (see Read more); `docs/superpowers/` holds past specs and plans |
| `extension/`, `reference/`, `jobright-*`, root `_*.py`, `_scraper_output*.txt` | Legacy material and third-party references: leave them alone |

## Production

- Vercel builds `frontend/` and serves the API from `api/index.py` (`vercel.json`). Production's Python packages are pinned in `api/requirements.txt`. **Every push to `main` deploys www.tailrd.ca**, so work on a branch and open a pull request.
- The database is Neon Postgres 17. The app creates its schema and runs its boot migrations at startup, against whatever `DATABASE_URL` names.
- GitHub Actions: `ci.yml` (every pull request), `holdout-guard.yml`, `match-engine-eval.yml`, `scrape-jobs.yml` (twice an hour; it calls the cron endpoints on www.tailrd.ca with `CRON_SECRET`), `ingest.yml` (the daily v2 runner, idle until the `INGEST_DATABASE_URL` secret exists) and `ingest-network-tests.yml` (nightly against live job boards, so a single red night is usually a board flaking).
- GitHub silently disables scheduled workflows in a public repository 60 days after the last commit. From day 50, `scrape-jobs.yml` fails on purpose as a warning. Any commit on `main` resets the clock.

## Local setup

- Python 3.12 (`.python-version`; Vercel and the ingest runner run 3.12). Two venvs:
    - `.venv` at the root, for the backend, built as CI builds it: `pip install -r backend/requirements.txt`, then `pip install pytest hypothesis reportlab pg8000==1.31.2 pre-commit`.
    - `match-engine/.venv`: `pip install -c constraints-ci-3.12.txt -e ".[ingest,eval,dev]"` from `match-engine/`.
- Node 24 or later with npm 11. CI uses Node 24, and `npm ci` is strict about the lockfiles.
- Check out with LF line endings (`git config core.autocrlf false` in the clone). CI and production are Linux, and the match engine pins its data files by sha256.
- Run `pre-commit install` once. The hook blocks commits that touch `match-engine/eval/corpora/holdout/`.
- `.env` at the root (git-ignored) is read by the backend and by Vite (`envDir: ".."`; only `VITE_*` names reach the browser). For local work it names a SQLite file (`DATABASE_URL=sqlite:///./data/autoapply.db`) and sets `JWT_SECRET`, `ENCRYPTION_KEY` and `FIT_TRACE_SALT` to local values, plus `REQUIRE_EMAIL_VERIFICATION=false` because there is no email service locally. For real job data, use a Neon development branch, never production. The AI features need `OPENAI_API_KEY`.

## Run it

Each in its own terminal, starting from the repo root:

```powershell
.venv\Scripts\python -m uvicorn backend.main:app --reload --port 8000   # the API; GET /health
cd frontend; npm run dev              # http://localhost:5173, proxies the API paths to :8000
cd chrome-extension; npm run watch    # then load chrome-extension/dist unpacked in chrome://extensions
```

Without an OpenAI key, `/health` answers `degraded`; that is expected locally. The extension's API address is a setting in its popup: point it at `http://localhost:8000` to test against the local API.

## Test

What CI runs. The backend suite always runs on a throwaway SQLite database, never on Neon. It takes about 20 minutes (5,300 tests), so run only the file you are working on while iterating.

```powershell
$env:DATABASE_URL = "sqlite:///./ci_test.db"; $env:JWT_SECRET = "ci-test-secret-not-used-in-prod"
.venv\Scripts\python -m pytest backend/tests -q -m "not network"
```

```bash
DATABASE_URL=sqlite:///./ci_test.db JWT_SECRET=ci-test-secret-not-used-in-prod .venv/Scripts/python -m pytest backend/tests -q -m "not network"
```

Three ingest test files (`test_queue.py`, `test_reclaim.py`, `test_run.py`) also need `INGEST_TEST_POSTGRES_URL` naming a scratch Postgres 17 database, and skip without it. The network tests run only with `RUN_NETWORK_TESTS=1`.

| Part | Commands |
|---|---|
| Frontend (`frontend/`) | `npx tsc --noEmit` (CI), `npm run build` (what Vercel runs), `npm test` (not run by CI) |
| Extension (`chrome-extension/`) | `npm run typecheck`, `npm run build`, `npm run test:smoke`, `npm test` |
| Match engine (`match-engine/`) | `make test`; `make eval-fast` is red by owner decision D-154 and does not block a pull request |

On Node 25 or later, the frontend's `npm test` needs `NODE_OPTIONS=--no-experimental-webstorage`: Node's own `localStorage` otherwise hides jsdom's.

## Rules

- Tests and local runs never point at production. The backend's `conftest.py` pins the OpenAI, Resend and Blob keys empty for every test run.
- Anything that runs on Vercel or in `ingest.yml` targets Python 3.12. A new third-party package for an ingest adapter goes in the hashed `requirements-ingest.txt`, because the Vercel bundle is near its size limit.
- In `match-engine/`, follow `match-engine/CLAUDE.md`: scoring code stays pure, weights change only through `proposals/`, and the holdout is never read.
- Commit messages: `type(scope): one plain sentence`, for example `fix(ingest): …`, `docs(scraper-v2): …` or `test(extension): …`.

## Read more

| Topic | Docs |
|---|---|
| Job ingestion, adapters, schedules | `docs/ingestion-pipeline.md`, `docs/scraper-v2/`, the README's Ingestion section |
| Match score | `docs/fit-engine.md`, `match-engine/SPEC.md`, `match-engine/BUILD.md`, `match-engine/EVAL.md` |
| Extension and autofill | `docs/architecture-extension-and-autofill.md`, `NOTES.md` (round reports, newest first), `docs/store-submission.md` |
| Visual design | `DESIGN.md` |
| AI cost | `docs/ai-cost-controls.md` |

The README's opening sections and `HANDOVER.md` (May 2026) predate in-house sign-in and the move to OpenAI; prefer the docs above.
