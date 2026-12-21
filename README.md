# LearnLoop AI — Skill-Gap Analyzer & Study Roadmap

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-stdlib-003B57?logo=sqlite&logoColor=white)
![Tests](https://img.shields.io/badge/backend_tests-51_passing-brightgreen)

**Pick a target role, rate your skills, and get a study roadmap that respects
prerequisites, fits your weekly schedule, and tracks your progress over time.**

Students preparing for internships usually know the *list* of skills a job
wants, but not what order to learn them in, how long it will take, or whether
they're actually improving. LearnLoop answers all three: an importance-weighted
**readiness score**, a **prerequisite-ordered roadmap** (TypeScript before
React, Python + SQL before REST APIs), a **week-by-week plan** built around
your hours/week, and **saved assessment history** with progress deltas.

> **Honest scope:** this is a portfolio/learning project. It is **not deployed
> and has no users yet**. Despite the name, the engine is **deterministic and
> explainable** — weighted gap scoring over a prerequisite graph — not a
> machine-learning model. Every number traces back to a formula you can read
> in [`backend/app/logic.py`](backend/app/logic.py).

## Features

- **4 seeded target roles** (Full-Stack, Frontend, Backend, Data intern),
  stored in the database — adding a role is a data change, not an engine change
- **Weighted readiness score** that caps over-qualification, so one strong
  skill can't mask gaps elsewhere
- **Prerequisite graph + topological ordering** (Kahn's algorithm with a
  priority tie-breaker); cycles are detected and reported, never looped on
- **Estimated study hours per skill** and a **week-by-week plan** generated
  from your weekly time budget
- **Persistent history** — every assessment is saved; re-assess later and see
  your readiness delta vs. last time, per role
- **Dashboard UI** — role picker, skill sliders, SVG readiness ring,
  current-vs-required skill bars, roadmap timeline, weekly plan cards,
  history with view/delete; loading, error, and empty states; keyboard- and
  screen-reader-friendly labels; responsive; light/dark via system theme
- **Clean API** — Pydantic validation, one consistent error envelope,
  OpenAPI docs at `/docs`, CORS configured for the local frontend

## Architecture

```mermaid
flowchart LR
    subgraph Frontend["Frontend — React + TypeScript (Vite)"]
        UI["Dashboard<br/>sliders · ring · timeline · history"]
        Client["Typed API client<br/>src/api.ts + src/types.ts"]
        UI --> Client
    end
    subgraph Backend["Backend — FastAPI"]
        API["API layer<br/>validation · error envelope · CORS"]
        Engine["Engine — app/logic.py<br/>gap scoring · topo sort · weekly plan<br/>(framework-free, stdlib only)"]
        Repo["Repository — app/db.py<br/>all SQL in one place"]
        API --> Engine
        API --> Repo
    end
    DB[("SQLite<br/>roles · prerequisites<br/>assessments · roadmaps")]
    Client -- "JSON over HTTP" --> API
    Repo --> DB
```

The layering is the point: `logic.py` has **zero dependencies** (pure Python,
unit-testable without a server), `db.py` owns all SQL behind a repository
interface, and `main.py` only validates input, maps errors to HTTP, and shapes
responses. [`backend/schema.sql`](backend/schema.sql) is the PostgreSQL
production schema with the same table design, plus a documented migration path.

### Tech stack

| Layer | Choice | Why |
|---|---|---|
| Engine | Pure Python 3.12 | Deterministic, explainable, trivially testable |
| API | FastAPI + Pydantic | Typed validation, free OpenAPI docs |
| Database | SQLite (stdlib `sqlite3`) | Zero-config local runs; schema mirrors Postgres |
| Frontend | React 18 + TypeScript + Vite | Typed components, fast builds, no chart lib needed |
| Tests | `unittest` + FastAPI `TestClient` | 51 tests: engine, graph, persistence, API |
| CI | GitHub Actions | Backend tests + frontend typecheck/build on every push |
| Containers | Docker + Compose | One-command full-stack local run |

## Quickstart

### Option A — run locally (two terminals)

```bash
# Terminal 1: backend  (http://localhost:8000, docs at /docs)
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

```bash
# Terminal 2: frontend  (http://localhost:5173)
cd frontend
npm install
npm run dev
```

The SQLite database is created and seeded automatically on first request at
`backend/data/learnloop.db` (override with `LEARNLOOP_DB_PATH`). Delete that
file to reset history.

### Option B — Docker Compose

```bash
docker compose up --build
# Frontend http://localhost:5173 · API http://localhost:8000/docs
```

### Try the API directly

```bash
curl -X POST http://localhost:8000/analyze \
  -H 'Content-Type: application/json' \
  -d '{"role": "full-stack-intern",
       "current_levels": {"Python": 3, "React": 2, "SQL": 2},
       "hours_per_week": 6}'
```

## API reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Service status, DB check, seeded roles, saved assessments |
| `GET` | `/roles` | All target roles with skill requirements + prerequisites |
| `GET` | `/roles/{slug}` | One role by slug |
| `POST` | `/analyze` | Score gaps, build roadmap + weekly plan, save to history (`"save": false` for preview) |
| `GET` | `/assessments?role=&limit=` | Saved history, newest first, each with progress delta |
| `GET` | `/assessments/{id}` | One assessment with levels, roadmap, and weekly plan |
| `DELETE` | `/assessments/{id}` | Delete a saved assessment |

All errors share one envelope, so clients parse exactly one shape:

```json
{ "error": { "code": "role_not_found", "message": "Unknown role: nope", "details": null } }
```

## How the engine works

1. **Gap scoring** — `priority = gap × importance`. A 3-level gap in a
   critical skill (importance 5) outranks a 3-level gap in a minor one.
2. **Readiness** — `Σ min(current, required) × importance / Σ required × importance`.
   The `min` cap stops over-qualification from hiding weak skills.
3. **Ordering** — Kahn's topological sort over the prerequisite graph; among
   skills whose prerequisites are satisfied, highest priority goes first.
   If the graph ever contains a cycle, the engine raises and names the
   skills involved instead of hanging.
4. **Time estimates** — `estimated_hours = gap × hours_per_level` (per-skill,
   stored in the catalog). The weekly plan packs skills sequentially into
   your hours/week budget, splitting a skill across week boundaries when
   needed; a dependent skill never starts before its prerequisite finishes.
5. **Progress** — each saved assessment stores readiness + roadmap; the delta
   vs. the previous assessment *for the same role* is computed with a
   correlated SQL subquery, so interleaved roles never pollute each other.

## Design decisions & tradeoffs

- **Deterministic engine, not ML.** Self-rated levels are subjective input;
  a transparent formula is more trustworthy (and debuggable) than a model
  trained on data that doesn't exist. The name is branding; the README and
  code say so plainly.
- **SQLite locally, Postgres schema ready.** `sqlite3` is stdlib, so tests and
  first runs need zero setup. `schema.sql` keeps the production design honest
  and the repository layer confines the dialect differences to one file.
- **Catalog seeded from code, read from DB.** First run is zero-config and
  catalog changes are reviewable in PRs, but runtime reads hit tables — the
  API never serves hardcoded dicts.
- **Sequential weekly plan.** Studying one skill at a time keeps prerequisite
  guarantees simple and the plan easy to follow. Parallel tracks would be a
  scheduling upgrade, not a correctness fix.
- **No auth yet.** Single-learner local app by design; `users` exists in the
  Postgres schema where it will slot in. Adding auth before deployment would
  be premature.
- **No chart library.** The readiness ring and skill bars are hand-rolled
  SVG/CSS — fewer dependencies, full control over accessibility labels.

## Testing

```bash
cd backend
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v   # 51 tests
```

- `tests/test_logic.py` — scoring, readiness capping/weighting, prerequisite
  ordering (including cycle detection), weekly-plan packing. **Stdlib only** —
  these run even without FastAPI installed.
- `tests/test_repository.py` — seeding idempotency, save/retrieve round-trips,
  per-role progress deltas, history filtering, delete, file-backed persistence
  across reopen.
- `tests/test_api.py` — `TestClient` end-to-end: health, catalog, analyze +
  delta flow, preview mode, error-envelope shapes, CORS, OpenAPI.

Frontend:

```bash
cd frontend
npm run typecheck   # tsc --noEmit
npm run build       # typecheck + production bundle
```

CI (`.github/workflows/ci.yml`) runs both suites on every push and PR.

## Project structure

```
learnloop-ai/
├── backend/
│   ├── app/
│   │   ├── logic.py      # engine: scoring, topo sort, weekly plan (no deps)
│   │   ├── catalog.py    # seed roles/skills/prerequisites
│   │   ├── db.py         # SQLite repository — all SQL lives here
│   │   └── main.py       # FastAPI app factory, schemas, error envelope
│   ├── tests/            # logic + repository + API tests (51)
│   ├── schema.sql        # PostgreSQL production schema + migration notes
│   ├── requirements.txt / requirements-dev.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── App.tsx       # dashboard state + layout
│   │   ├── components.tsx# ring, bars, timeline, weekly plan, history
│   │   ├── api.ts        # typed client, error-envelope parsing
│   │   ├── types.ts      # mirrors backend response models
│   │   └── styles.css    # responsive, light/dark, no external assets
│   └── Dockerfile        # multi-stage build → nginx
├── docker-compose.yml
└── .github/workflows/ci.yml
```

## Limitations & roadmap

Honest limitations today: not deployed, no users, no auth, self-rated levels
(subject to over/under-confidence), hour estimates are heuristics, and the
weekly plan is sequential-only.

Natural next steps, in order: deploy (backend + static frontend) → auth +
per-user history on Postgres → quiz-based skill verification instead of pure
self-rating → resource links per roadmap item → calendar export of the weekly
plan.

## Interview talking points

- Why the engine is framework-free: testability and reuse — the API layer is
  a thin adapter, and 36 of the 51 tests need no third-party packages at all.
- Kahn's algorithm with a priority tie-breaker: how the roadmap stays both
  learnable (prerequisites first) and impact-ordered, and why cycle-safety
  falls out of the algorithm for free.
- The readiness cap: the bug it prevents (expert Python masking zero SQL).
- Repository pattern + seed-from-code/read-from-DB: zero-config first run
  without hardcoded runtime data.
- One error envelope across validation, domain, and routing errors — and how
  the frontend parses exactly one shape.
- SQLite → Postgres migration: what actually changes (driver, placeholders,
  `DATABASE_URL`) and what doesn't (engine, table design, queries' structure).

### Questions to be able to answer before citing this project

1. Walk through what happens, layer by layer, when a user clicks "Build my roadmap."
2. Why is readiness importance-weighted *and* capped? Give a numeric example.
3. How does the topological sort choose between two ready skills? What if the graph has a cycle?
4. How is the progress delta computed, and why per-role?
5. What does Pydantic validate vs. what does the engine validate? Why both?
6. How would you add a new target role? A new skill with prerequisites?
7. What breaks first with 1,000 concurrent users, and what's the fix order?
8. Why SQLite here and Postgres in `schema.sql`? What would you change to migrate?

## Resume bullets (truthful)

- Built **LearnLoop AI**, a full-stack skill-gap analyzer (React/TypeScript +
  FastAPI + SQLite) that scores readiness for target roles and generates a
  prerequisite-ordered study roadmap with a week-by-week plan from a
  topological-sort engine over a skill dependency graph.
- Designed a layered backend — dependency-free scoring engine, repository
  pattern over SQLite with a PostgreSQL production schema, and a typed API
  with consistent error handling — covered by 51 unit/API tests and GitHub
  Actions CI.
- Implemented persistent assessment history with per-role progress deltas and
  a responsive, accessible dashboard (SVG readiness visualization, roadmap
  timeline, light/dark themes) with Docker Compose for one-command local runs.

## License

MIT — see [LICENSE](LICENSE).
