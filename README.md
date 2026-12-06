# InterviewIQ

AI-powered mock interview practice that meets you where you are — typing, then voice, then camera — and remembers how you're doing.

> Most interview prep tools assume you're already comfortable being evaluated. InterviewIQ doesn't. Start by typing. Try your voice. Then the camera. And every session builds on the last one, because the tool keeps your stories, your scores, and your delivery trends.

## The problem

Behavioral interviews reward one skill above all: telling a true story well under pressure. Generic question lists don't teach that — they can't tell when you inflate a number, dodge the question, or ramble at 200 words per minute. InterviewIQ practices the way a good coach would: from *your* resume, *your* stories, and *your* history.

## Three signature pieces

**1. A story bank with consistency flags.** Your experience becomes 20 first-person stories, each linked to canonical resume facts. Every practice attempt is checked against those facts — quote the wrong number and the attempt is flagged, exactly like a typed answer, whether you typed it or spoke it.

**2. Practice that remembers you.** Weak-spot rankings across your full history feed tonight's adaptive set (weakest stories, gaps for your target role, one stale story — each with a one-line reason), plus an evening nudge and a five-minute daily mode.

**3. A confidence ladder with delivery trends.** Typing → voice → camera rungs, earned not assumed. Voice and camera answers are transcribed and scored like typed ones, with speaking pace and filler words tracked as trends per story — never one-off judgments.

Underneath it all, a **dbt analytics layer** models every session, score, and delivery metric into tested marts, with a Streamlit dashboard on top.

![Practice session](Doc/screenshots/session.png)
![Consistency flag](Doc/screenshots/consistency-flag.png)
![Progress dashboard](Doc/screenshots/dashboard.png)

*Screenshots are captured during the demo walkthrough (see Demo below). To refresh them: run a daily practice session, answer with a deliberately wrong number to show the flag, and open the dashboard.*

## Status

Revival build, stages 1–6 complete (baseline → story bank → memory → ladder → voice/camera → dbt analytics). The browser UI is still the Phase 0 shell — the full experience runs through the API today.

## Quick Start

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (includes Docker Compose)
- [Git](https://git-scm.com/)
- An [Anthropic API key](https://console.anthropic.com/) (question generation and scoring call Claude; everything else runs without it)

### Run locally

```bash
# Clone the repo
git clone https://github.com/Kaustubhk28/InterviewIQ.git
cd InterviewIQ

# Copy environment variables and add your key
cp .env.example .env
# Edit .env: set ANTHROPIC_API_KEY

# Start all services (first time takes 2-3 minutes)
docker compose up --build

# Backend API:   http://localhost:8000
# API docs:      http://localhost:8000/api/docs
# Frontend:      http://localhost:5173
# Health check:  http://localhost:8000/api/v1/health
```

Without `ANTHROPIC_API_KEY`, the stack still starts and every non-AI endpoint works (story bank, weak spots, tonight's set, ladder, nudge, delivery trends); AI endpoints return a clear 502 telling you the key is missing.

### Analytics (optional)

```bash
# Build the dbt image once, then model + test the practice data
docker build -t interviewiq-analytics analytics
docker run --rm --network interviewiq_interviewiq-net \
  -e POSTGRES_HOST=postgres interviewiq-analytics dbt build

# Progress dashboard (separate profile — never starts with the main stack)
docker compose --profile analytics up dashboard --build
# Dashboard: http://localhost:8501
```

### Demo (two minutes, no real data)

The demo runs entirely on the generic sample bank — never your stories, resume, or practice history:

```bash
# Import the demo bank for any user id (see API docs for user creation)
docker compose exec backend python scripts/import_story_bank.py \
  --file seed_data/demo_story_bank.json --source demo

# Then: pick tonight's top story, answer once with a wrong number to show
# the flag, and open the dashboard to show ratings move.
```

Demo data lives in `backend/seed_data/demo_story_bank.json` — one fictional person, invented numbers. Real story banks (`pilot_story_bank.json`, `draft2_story_bank.json`), resume files, and practice history stay out of anything public.

### Common commands

```bash
# Stop all services (data is preserved)
docker compose down

# Stop and DELETE all data (fresh start)
docker compose down -v

# Run backend tests (88 tests, live Postgres + Redis)
docker compose exec backend python -m pytest

# Day-to-day practice API (see /api/docs for the full surface)
curl http://localhost:8000/api/v1/users/<id>/tonights-set
curl http://localhost:8000/api/v1/users/<id>/nudge
```

## Project structure

```
InterviewIQ/
├── analytics/              # dbt project (models, macros, tests) + Streamlit dashboard
│   ├── models/             # staging → intermediate → marts
│   └── dashboard/app.py    # Progress dashboard (optional compose profile)
├── backend/                # FastAPI + WebSocket application
│   ├── app/
│   │   ├── api/v1/         # REST endpoints + voice/camera WebSocket streams
│   │   ├── models/         # SQLAlchemy models
│   │   ├── schemas/        # Pydantic request/response schemas
│   │   └── services/       # Claude, story bank, ladder, delivery metrics
│   ├── scripts/            # Story bank importer
│   ├── seed_data/          # Pilot, Draft 2, and demo story banks (JSON)
│   ├── tests/              # Pytest suite (88 tests)
│   └── Dockerfile
├── frontend/               # React shell (full interview UI tracked separately)
├── infra/
│   ├── postgres/           # SQL schema, auto-applied on first start
│   └── redis/              # Redis configuration
├── Doc/                    # Plans, screenshots, revival notes
├── .github/workflows/      # CI pipeline (lint + tests on push/PR to main)
├── docker-compose.yml      # Local orchestration (+ optional analytics profile)
└── .env.example            # Environment variable template
```

## Tech stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| Backend | FastAPI + WebSocket | REST API and real-time interview sessions |
| Database | PostgreSQL 16 | Primary data store (UUID PKs, JSONB facts and snapshots) |
| LLM | Claude Sonnet | Question generation, answer scoring, feedback |
| Voice | Web Speech API (browser) + WebSocket | On-device transcription, no audio upload, no paid STT |
| Analytics | dbt Core (Docker) + Streamlit | Tested marts and progress dashboard |
| CI/CD | GitHub Actions | Lint (ruff, eslint) + tests on push/PR to main |
| Infra | Docker Compose | Local orchestration |

## Build phases

- [x] **Stage 1** — Baseline (verified stack, end-to-end MVP, 37 green tests)
- [x] **Stage 2** — Story bank as curriculum (Draft 2 import, validation, practice attempts)
- [x] **Stage 3** — Consistency checking (fact flags, same path for typed and spoken)
- [x] **Stage 4** — Memory layer (weak spots, adaptive tonight's set, daily mode + nudge)
- [x] **Stage 5** — Confidence ladder (typing → voice → camera, delivery trends)
- [x] **Stage 6** — Practice analytics (dbt models, tests, docs, Streamlit dashboard)
- [ ] **Stage 7** — Portfolio (README, demo, public-or-private decision)

## Contributing

1. Fork the repo
2. Create a feature branch (`git checkout -b feature/your-feature`)
3. Commit your changes
4. Push to your fork (`git push origin feature/your-feature`)
5. Open a pull request (CI must be green)

## License

MIT
