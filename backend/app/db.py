"""SQLite persistence layer (repository pattern) for LearnLoop AI.

Why SQLite + stdlib ``sqlite3``: zero-config local runs and tests that work
anywhere, while the table design mirrors ``backend/schema.sql`` (the
PostgreSQL production schema) closely enough that migrating is a
connection-string and dialect exercise, not a redesign. All SQL lives in
this module; the API layer never writes queries inline.

Tables
------
- ``skills`` / ``target_roles`` / ``role_requirements`` /
  ``skill_prerequisites`` — the seeded role catalog (see ``catalog.py``).
- ``assessments`` / ``assessment_levels`` / ``roadmap_items`` — every saved
  analysis, so history and progress deltas survive restarts.

There is intentionally no user/auth table yet: this is a single-learner
local portfolio app. ``schema.sql`` shows where ``users`` slots in.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .catalog import CATALOG
from .logic import GapItem, SkillRequirement, progress_delta

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "learnloop.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS skills (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS target_roles (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    slug        TEXT NOT NULL UNIQUE,
    title       TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS role_requirements (
    role_id         INTEGER NOT NULL REFERENCES target_roles(id) ON DELETE CASCADE,
    skill_id        INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    required_level  INTEGER NOT NULL CHECK (required_level BETWEEN 0 AND 5),
    importance      INTEGER NOT NULL CHECK (importance BETWEEN 1 AND 5),
    hours_per_level INTEGER NOT NULL CHECK (hours_per_level > 0),
    PRIMARY KEY (role_id, skill_id)
);
CREATE TABLE IF NOT EXISTS skill_prerequisites (
    role_id              INTEGER NOT NULL REFERENCES target_roles(id) ON DELETE CASCADE,
    skill_id             INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    prerequisite_skill_id INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    PRIMARY KEY (role_id, skill_id, prerequisite_skill_id),
    CHECK (skill_id <> prerequisite_skill_id)
);
CREATE TABLE IF NOT EXISTS assessments (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    role_id           INTEGER NOT NULL REFERENCES target_roles(id) ON DELETE CASCADE,
    readiness_percent REAL NOT NULL CHECK (readiness_percent BETWEEN 0 AND 100),
    hours_per_week    REAL NOT NULL CHECK (hours_per_week > 0),
    total_estimated_hours INTEGER NOT NULL DEFAULT 0,
    created_at        TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assessment_levels (
    assessment_id INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    skill_id      INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    current_level INTEGER NOT NULL CHECK (current_level BETWEEN 0 AND 5),
    PRIMARY KEY (assessment_id, skill_id)
);
CREATE TABLE IF NOT EXISTS roadmap_items (
    assessment_id   INTEGER NOT NULL REFERENCES assessments(id) ON DELETE CASCADE,
    skill_id        INTEGER NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    position        INTEGER NOT NULL,
    current_level   INTEGER NOT NULL,
    required_level  INTEGER NOT NULL,
    gap             INTEGER NOT NULL,
    priority_score  REAL NOT NULL,
    estimated_hours INTEGER NOT NULL,
    suggested_weeks INTEGER NOT NULL,
    PRIMARY KEY (assessment_id, position)
);
CREATE INDEX IF NOT EXISTS idx_assessments_role_created
    ON assessments(role_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_roadmap_assessment
    ON roadmap_items(assessment_id, position);
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Repository:
    """All database access for LearnLoop. One instance per process."""

    def __init__(self, db_path: str | Path | None = None):
        if db_path is None:
            db_path = os.environ.get("LEARNLOOP_DB_PATH", str(DEFAULT_DB_PATH))
        self.db_path = str(db_path)
        self._lock = threading.Lock()
        self._memory_conn: sqlite3.Connection | None = None
        self._initialized = False

    # -- connection handling -------------------------------------------------
    @contextmanager
    def _connect(self):
        """Yield a connection; ``:memory:`` reuses one (tests), files open per call.

        Opening per call keeps FastAPI's threadpool safe without pooling
        complexity at this scale; SQLite handles it fine.
        """
        if self.db_path == ":memory:":
            with self._lock:
                if self._memory_conn is None:
                    self._memory_conn = self._new_connection()
                yield self._memory_conn
                self._memory_conn.commit()
            return
        conn = self._new_connection()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _new_connection(self) -> sqlite3.Connection:
        if self.db_path != ":memory:":
            Path(self.db_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    # -- setup / seeding ------------------------------------------------------
    def initialize(self) -> None:
        """Create tables if needed and seed the role catalog (idempotent)."""
        if self._initialized:
            return
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            self._seed_catalog(conn)
        self._initialized = True

    def _seed_catalog(self, conn: sqlite3.Connection) -> None:
        for role in CATALOG:
            conn.execute(
                "INSERT INTO target_roles (slug, title, description) VALUES (?, ?, ?) "
                "ON CONFLICT(slug) DO UPDATE SET title=excluded.title, "
                "description=excluded.description",
                (role.slug, role.title, role.description),
            )
            role_id = conn.execute(
                "SELECT id FROM target_roles WHERE slug = ?", (role.slug,)
            ).fetchone()["id"]
            skill_ids: dict[str, int] = {}
            for req in role.requirements:
                skill_ids[req.name] = self._upsert_skill(conn, req.name)
                conn.execute(
                    "INSERT INTO role_requirements "
                    "(role_id, skill_id, required_level, importance, hours_per_level) "
                    "VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(role_id, skill_id) DO UPDATE SET "
                    "required_level=excluded.required_level, "
                    "importance=excluded.importance, "
                    "hours_per_level=excluded.hours_per_level",
                    (role_id, skill_ids[req.name], req.required_level,
                     req.importance, req.hours_per_level),
                )
            for req in role.requirements:
                for prereq in req.prerequisites:
                    prereq_id = skill_ids.get(prereq) or self._upsert_skill(conn, prereq)
                    conn.execute(
                        "INSERT OR IGNORE INTO skill_prerequisites "
                        "(role_id, skill_id, prerequisite_skill_id) VALUES (?, ?, ?)",
                        (role_id, skill_ids[req.name], prereq_id),
                    )

    @staticmethod
    def _upsert_skill(conn: sqlite3.Connection, name: str) -> int:
        conn.execute("INSERT OR IGNORE INTO skills (name) VALUES (?)", (name,))
        return conn.execute("SELECT id FROM skills WHERE name = ?", (name,)).fetchone()["id"]

    def health(self) -> dict:
        self.initialize()
        with self._connect() as conn:
            conn.execute("SELECT 1").fetchone()
            roles = conn.execute("SELECT COUNT(*) AS n FROM target_roles").fetchone()["n"]
            assessments = conn.execute(
                "SELECT COUNT(*) AS n FROM assessments"
            ).fetchone()["n"]
        return {"database": "ok", "roles_seeded": roles, "assessments_saved": assessments}

    # -- role catalog ---------------------------------------------------------
    def list_roles(self) -> list[dict]:
        self.initialize()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT slug, title, description FROM target_roles ORDER BY slug"
            ).fetchall()
            return [
                {**dict(row), "skills": self._role_skills(conn, row["slug"])}
                for row in rows
            ]

    def get_role(self, slug: str) -> dict | None:
        self.initialize()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT slug, title, description FROM target_roles WHERE slug = ?",
                (slug,),
            ).fetchone()
            if row is None:
                return None
            return {**dict(row), "skills": self._role_skills(conn, slug)}

    def _role_skills(self, conn: sqlite3.Connection, slug: str) -> list[dict]:
        rows = conn.execute(
            """
            SELECT s.name, rr.required_level, rr.importance, rr.hours_per_level
            FROM role_requirements rr
            JOIN target_roles tr ON tr.id = rr.role_id
            JOIN skills s ON s.id = rr.skill_id
            WHERE tr.slug = ?
            ORDER BY rr.importance DESC, s.name
            """,
            (slug,),
        ).fetchall()
        prereq_rows = conn.execute(
            """
            SELECT s.name AS skill, p.name AS prerequisite
            FROM skill_prerequisites sp
            JOIN target_roles tr ON tr.id = sp.role_id
            JOIN skills s ON s.id = sp.skill_id
            JOIN skills p ON p.id = sp.prerequisite_skill_id
            WHERE tr.slug = ?
            ORDER BY s.name, p.name
            """,
            (slug,),
        ).fetchall()
        prereqs: dict[str, list[str]] = {}
        for r in prereq_rows:
            prereqs.setdefault(r["skill"], []).append(r["prerequisite"])
        return [
            {
                "name": r["name"],
                "required_level": r["required_level"],
                "importance": r["importance"],
                "hours_per_level": r["hours_per_level"],
                "prerequisites": prereqs.get(r["name"], []),
            }
            for r in rows
        ]

    def get_requirements(self, slug: str) -> list[SkillRequirement] | None:
        """Engine-ready requirements for a role, or ``None`` if unknown."""
        role = self.get_role(slug)
        if role is None:
            return None
        return [
            SkillRequirement(
                name=s["name"],
                required_level=s["required_level"],
                importance=s["importance"],
                prerequisites=tuple(s["prerequisites"]),
                hours_per_level=s["hours_per_level"],
            )
            for s in role["skills"]
        ]

    # -- assessments ------------------------------------------------------------
    def save_assessment(
        self,
        role_slug: str,
        readiness: float,
        hours_per_week: float,
        current_levels: dict[str, int],
        roadmap: list[GapItem],
    ) -> dict:
        """Persist an analysis; returns it with progress vs. the previous one."""
        self.initialize()
        created_at = _utc_now_iso()
        total_hours = sum(item.estimated_hours for item in roadmap)
        with self._connect() as conn:
            role = conn.execute(
                "SELECT id FROM target_roles WHERE slug = ?", (role_slug,)
            ).fetchone()
            if role is None:
                raise ValueError(f"Unknown role: {role_slug}")
            previous = conn.execute(
                "SELECT id, readiness_percent FROM assessments "
                "WHERE role_id = ? ORDER BY id DESC LIMIT 1",
                (role["id"],),
            ).fetchone()
            cursor = conn.execute(
                "INSERT INTO assessments "
                "(role_id, readiness_percent, hours_per_week, total_estimated_hours, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (role["id"], readiness, hours_per_week, total_hours, created_at),
            )
            assessment_id = cursor.lastrowid
            for skill, level in current_levels.items():
                skill_id = self._upsert_skill(conn, skill)
                conn.execute(
                    "INSERT INTO assessment_levels (assessment_id, skill_id, current_level) "
                    "VALUES (?, ?, ?)",
                    (assessment_id, skill_id, level),
                )
            for item in roadmap:
                skill_id = self._upsert_skill(conn, item.skill)
                conn.execute(
                    "INSERT INTO roadmap_items (assessment_id, skill_id, position, "
                    "current_level, required_level, gap, priority_score, "
                    "estimated_hours, suggested_weeks) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (assessment_id, skill_id, item.position, item.current_level,
                     item.required_level, item.gap, item.priority_score,
                     item.estimated_hours, item.suggested_weeks),
                )
        return {
            "id": assessment_id,
            "created_at": created_at,
            "progress": self._progress(readiness, previous),
        }

    @staticmethod
    def _progress(readiness: float, previous_row) -> dict | None:
        if previous_row is None:
            return None
        return {
            "previous_assessment_id": previous_row["id"],
            "previous_readiness_percent": previous_row["readiness_percent"],
            "delta_percent": progress_delta(readiness, previous_row["readiness_percent"]),
        }

    def list_assessments(self, role_slug: str | None = None, limit: int = 50) -> list[dict]:
        """Newest-first history; each entry carries its delta vs. the prior
        assessment *for the same role*, found with a correlated subquery so
        the delta is correct no matter how roles interleave in history."""
        self.initialize()
        limit = max(1, min(limit, 200))
        query = """
            SELECT a.id, tr.slug AS role, tr.title AS role_title,
                   a.readiness_percent, a.hours_per_week,
                   a.total_estimated_hours, a.created_at,
                   (SELECT p.id FROM assessments p
                     WHERE p.role_id = a.role_id AND p.id < a.id
                     ORDER BY p.id DESC LIMIT 1) AS prev_id,
                   (SELECT p.readiness_percent FROM assessments p
                     WHERE p.role_id = a.role_id AND p.id < a.id
                     ORDER BY p.id DESC LIMIT 1) AS prev_readiness
            FROM assessments a JOIN target_roles tr ON tr.id = a.role_id
        """
        params: tuple = ()
        if role_slug:
            query += " WHERE tr.slug = ?"
            params = (role_slug,)
        query += " ORDER BY a.id DESC LIMIT ?"
        with self._connect() as conn:
            rows = [dict(r) for r in conn.execute(query, params + (limit,)).fetchall()]
        for row in rows:
            prev_id = row.pop("prev_id")
            prev_readiness = row.pop("prev_readiness")
            row["progress"] = (
                {
                    "previous_assessment_id": prev_id,
                    "previous_readiness_percent": prev_readiness,
                    "delta_percent": progress_delta(
                        row["readiness_percent"], prev_readiness
                    ),
                }
                if prev_id is not None
                else None
            )
        return rows

    def get_assessment(self, assessment_id: int) -> dict | None:
        self.initialize()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT a.id, tr.slug AS role, tr.title AS role_title, a.role_id,
                       a.readiness_percent, a.hours_per_week,
                       a.total_estimated_hours, a.created_at
                FROM assessments a JOIN target_roles tr ON tr.id = a.role_id
                WHERE a.id = ?
                """,
                (assessment_id,),
            ).fetchone()
            if row is None:
                return None
            levels = conn.execute(
                "SELECT s.name, al.current_level FROM assessment_levels al "
                "JOIN skills s ON s.id = al.skill_id WHERE al.assessment_id = ? "
                "ORDER BY s.name",
                (assessment_id,),
            ).fetchall()
            items = conn.execute(
                "SELECT s.name AS skill, ri.position, ri.current_level, "
                "ri.required_level, ri.gap, ri.priority_score, ri.estimated_hours, "
                "ri.suggested_weeks FROM roadmap_items ri "
                "JOIN skills s ON s.id = ri.skill_id WHERE ri.assessment_id = ? "
                "ORDER BY ri.position",
                (assessment_id,),
            ).fetchall()
            previous = conn.execute(
                "SELECT id, readiness_percent FROM assessments "
                "WHERE role_id = ? AND id < ? ORDER BY id DESC LIMIT 1",
                (row["role_id"], assessment_id),
            ).fetchone()
            skills_meta = {s["name"]: s for s in self._role_skills(conn, row["role"])}

        roadmap = []
        for item in items:
            entry = dict(item)
            entry["prerequisites"] = skills_meta.get(entry["skill"], {}).get(
                "prerequisites", []
            )
            roadmap.append(entry)
        result = dict(row)
        result.pop("role_id")
        result["current_levels"] = {r["name"]: r["current_level"] for r in levels}
        result["roadmap"] = roadmap
        result["progress"] = self._progress(row["readiness_percent"], previous)
        return result

    def delete_assessment(self, assessment_id: int) -> bool:
        self.initialize()
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM assessments WHERE id = ?", (assessment_id,)
            )
            return cursor.rowcount > 0
