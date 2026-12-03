# REVIVAL.md — Stage 1 findings

Baseline: branch `revival/stage-1-baseline` off `main` @ b435509 (Phase 2, June 9 2026).
Evening 1 (Dec 2): stack rebuilt and verified — health `{"status":"healthy","database":"connected","redis":"connected"}`,
API docs 200, frontend 200, Postgres/Redis healthy, June data (`pgdata` volume) intact.
Evening 2 (Dec 2): full MVP walkthrough driven through the real API (see Evidence).
Backend suite: 37 passed.

## Blockers

### B1. Retired Claude model broke every AI call — FIXED
- `claude-sonnet-4-5` was retired 2026-11-30. Every Claude-backed endpoint returned 502
  (`POST /jd` → "AI parsing failed", Anthropic 404 `not_found_error`).
- This blocked JD parsing, gap analysis, question generation, answer scoring, summaries, and resume extraction.
- Fix: `_MODEL` → `claude-sonnet-4-6` in `backend/app/services/claude_service.py` and
  `backend/app/services/interview_service.py` (verified live via `GET /v1/models` on the account).
- Note: the two services each hardcode their own `_MODEL` constant — worth unifying in Stage 6 cleanup.

### B2. No interview UI in the browser — product blocker, not an API blocker
- `frontend/src/App.jsx` is still the Phase 0 health-status shell. JD upload, gap analysis,
  the interview, and the report are only reachable via the API / API docs.
- Evening 2 was completed through the API; a user in the browser cannot practice at all yet.

## Non-blockers / observations

- **Latency:** Claude-backed calls took 6–24s (JD parse 6s, gap analysis 24s, question gen 24s,
  each answer ~10s, summary 18s). Acceptable for practice, but the UI will need loading states.
  One pure-DB `GET /users/{id}` took 11–17s (likely cold connection pool after idle) — watch it.
- **Scoring sanity:** totals 52/48/48/60/80 across 5 answers. The scorer correctly flagged two
  answers as not addressing the generated question (deliberately mismatched canned answers),
  and the STAR-complete answer scored highest (80, full STAR). Dimension scores (1–5 each)
  roll up consistently. No nonsense scores observed.
- **Personalization works:** generated questions referenced the JD's gap (SQL window functions)
  and resume specifics; gap analysis returned 90% readiness (6 strong / 3 partial / 1 gap)
  with sensible bridge suggestions against the real resume (45 skills, 4 yrs).
- **Resume onboarding works for new users:** fresh user + PDF upload → S3 store, text extraction,
  16 skills extracted in ~8s. Not blocked by S3/config.
- **Walkthrough used Nova Health Systems Data Analyst JD** (sample standing in for a tracker role).
  Re-run with a real tracker JD in Stage 3.

## Evidence

- Session `5dd27ed1-fc9f-459e-992b-f46dc72665c8`, JD `3bcf773c-aea0-432c-a626-32a979f738ec`
- Overall score 57.6, 5/5 questions answered and scored, executive summary generated,
  `GET /sessions/{id}/summary` returned all 5 Q&A pairs.
- Walkthrough script: `evening2_walkthrough.py` (kept for re-runs), log: `evening2_log.txt`.

## Next (Evening 3 / Stage 2)

1. Re-run this same flow from a cold `docker compose down && up` to prove it is not a one-off.
2. Confirm GitHub Actions CI is green on this branch.
3. Stage 2 picks up B2-adjacent work only per plan order; UI build is not in Stage 2 — track separately.
