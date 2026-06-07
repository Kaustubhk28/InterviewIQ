# InterviewIQ

AI-powered mock interview platform that meets you where you are.

> Most interview prep tools assume you're already comfortable being evaluated. InterviewIQ doesn't. Start by just typing. Then try your voice. Then the camera. We'll get there together.

## Status

**Phase 0 — Setup** (complete)

## Quick Start

### Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (includes Docker Compose)
- [Git](https://git-scm.com/)

### Run Locally

```bash
# Clone the repo
git clone https://github.com/YOUR_USERNAME/InterviewIQ.git
cd InterviewIQ

# Copy environment variables
cp .env.example .env

# Start all services (first time takes 2-3 minutes)
docker compose up --build

# Backend API:   http://localhost:8000
# Frontend:      http://localhost:5173
# API Docs:      http://localhost:8000/api/docs
# Health Check:  http://localhost:8000/api/v1/health
```

### Common Commands

```bash
# Stop all services (data is preserved)
docker compose down

# Stop and DELETE all data (fresh start)
docker compose down -v

# Tail backend logs
docker compose logs backend -f

# Connect to the database
docker compose exec postgres psql -U interviewiq -d interviewiq

# Run backend tests
docker compose exec backend pytest tests/ -v
```

## Tech Stack

| Layer | Technology | Purpose |
|-------|-----------|---------|
| Backend | FastAPI + WebSocket | REST API and real-time interview sessions |
| Database | PostgreSQL 16 | Primary data store (15 tables, UUID PKs) |
| Cache | Redis 7 | Session state, rate limiting |
| Agents | LangGraph + MCP | Multi-agent interview orchestration |
| LLM | Claude Sonnet | Question generation, scoring, feedback |
| Frontend | React 18 + Vite | User interface |
| Analytics | dbt Core | Data transformation and metrics |
| Dashboard | Streamlit | Progress tracking and visualization |
| CI/CD | GitHub Actions | Automated lint, test, and build |
| Infra | Docker Compose | Local development environment |

## Project Structure

```
InterviewIQ/
├── backend/               # FastAPI application
│   ├── app/
│   │   ├── api/v1/        # Versioned API endpoints
│   │   ├── models/        # SQLAlchemy models
│   │   ├── schemas/       # Pydantic request/response schemas
│   │   └── config.py      # Environment configuration
│   ├── tests/             # Pytest test suite
│   └── Dockerfile
├── frontend/              # React application
│   ├── src/
│   └── Dockerfile
├── infra/
│   ├── postgres/          # SQL schema (auto-applied on first start)
│   └── redis/             # Redis configuration
├── .github/workflows/     # CI pipeline
├── docker-compose.yml     # Local dev orchestration
└── .env.example           # Environment variable template
```

## Build Phases

- [x] **Phase 0** — Setup (repo, Docker, schema, FastAPI skeleton, React shell, CI)
- [ ] **Phase 1** — JD Engine (resume parser, gap analysis, prep profile)
- [ ] **Phase 2** — Behavioral Core (LangGraph agents, text interview, reports)
- [ ] **Phase 3** — Voice (speech-to-text, filler word detection)
- [ ] **Phase 4** — Camera (facial confidence scoring)
- [ ] **Phase 5** — Technical Modes (SQL sandbox, Python sandbox)
- [ ] **Phase 6** — Analytics (dbt models, Streamlit dashboard)
- [ ] **Phase 7** — Mentor Mode (sharing, annotations)
- [ ] **Phase 8** — Polish (PDF reports, email delivery, demo video)

**MVP = Phases 0-2**: JD upload, gap analysis, text behavioral interview with LangGraph scoring, feedback report.

## Contributing

This project follows a phase-based development approach. See the build phases above for the current roadmap.

1. Fork the repo
2. Create a feature branch (`git checkout -b feature/your-feature`)
3. Commit your changes
4. Push to the branch (`git push origin feature/your-feature`)
5. Open a Pull Request

## License

MIT
