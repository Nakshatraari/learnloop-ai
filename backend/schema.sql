-- LearnLoop AI — PostgreSQL production schema.
--
-- The app runs locally on SQLite (see app/db.py) with the same table design.
-- This file is the production target: identical entities and constraints,
-- plus a `users` table for when auth/multi-learner support lands.
--
-- Migration path (SQLite -> PostgreSQL):
--   1. Provision Postgres and apply this file.
--   2. Swap the sqlite3 connection in app/db.py for psycopg/SQLAlchemy and
--      change `?` placeholders to `%s` (queries are otherwise standard SQL:
--      joins, correlated subqueries, CHECK constraints, ON CONFLICT upserts).
--   3. Point LEARNLOOP_DB_PATH's replacement (DATABASE_URL) at Postgres and
--      re-run the seed; assessments can be copied table-by-table because
--      column names match.
-- Nothing in app/logic.py changes — the engine never touches the database.

CREATE TABLE users (
    id           SERIAL PRIMARY KEY,
    email        TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE skills (
    id   SERIAL PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE target_roles (
    id          SERIAL PRIMARY KEY,
    slug        TEXT NOT NULL UNIQUE,
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT ''
);

-- Many-to-many: a role requires many skills; a skill appears in many roles.
CREATE TABLE role_requirements (
    role_id         INTEGER NOT NULL REFERENCES target_roles(id) ON DELETE CASCADE,
    skill_id        INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    required_level  INTEGER NOT NULL CHECK (required_level BETWEEN 0 AND 5),
    importance      INTEGER NOT NULL CHECK (importance BETWEEN 1 AND 5),
    hours_per_level INTEGER NOT NULL CHECK (hours_per_level > 0),
    PRIMARY KEY (role_id, skill_id)
);

-- Prerequisite graph edges, scoped per role (React needs TypeScript for the
-- frontend role; the same skill could have different edges elsewhere).
CREATE TABLE skill_prerequisites (
    role_id               INTEGER NOT NULL REFERENCES target_roles(id) ON DELETE CASCADE,
    skill_id              INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    prerequisite_skill_id INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, skill_id, prerequisite_skill_id),
    CHECK (skill_id <> prerequisite_skill_id)
);

CREATE TABLE assessments (
    id                    SERIAL PRIMARY KEY,
    -- Nullable until auth ships; the local SQLite build has no users table.
    user_id               INTEGER REFERENCES users(id) ON DELETE CASCADE,
    role_id               INTEGER NOT NULL REFERENCES target_roles(id) ON DELETE CASCADE,
    readiness_percent     NUMERIC(5,1) NOT NULL
                          CHECK (readiness_percent BETWEEN 0 AND 100),
    hours_per_week        NUMERIC(4,1) NOT NULL CHECK (hours_per_week > 0),
    total_estimated_hours INTEGER NOT NULL DEFAULT 0,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE assessment_levels (
    assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    skill_id      INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    current_level INTEGER NOT NULL CHECK (current_level BETWEEN 0 AND 5),
    PRIMARY KEY (assessment_id, skill_id)
);

CREATE TABLE roadmap_items (
    assessment_id   INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    skill_id        INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    position        INTEGER NOT NULL,
    current_level   INTEGER NOT NULL,
    required_level  INTEGER NOT NULL,
    gap             INTEGER NOT NULL,
    priority_score  NUMERIC(6,2) NOT NULL,
    estimated_hours INTEGER NOT NULL,
    suggested_weeks INTEGER NOT NULL,
    PRIMARY KEY (assessment_id, position)
);

-- History lookups: newest assessments per role, and "previous assessment
-- for this role" (progress delta) both ride this index.
CREATE INDEX idx_assessments_role_created
    ON assessments(role_id, created_at DESC, id DESC);
CREATE INDEX idx_assessments_user ON assessments(user_id);
CREATE INDEX idx_roadmap_assessment ON roadmap_items(assessment_id, position);
