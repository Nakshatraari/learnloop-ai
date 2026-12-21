"""Seed catalog: target roles, skill requirements, and prerequisite graph.

This module is *seed data*, not runtime state. On startup the repository
(``db.py``) writes it into SQLite tables (``target_roles``, ``skills``,
``role_requirements``, ``skill_prerequisites``) and every API read after
that comes from the database — so adding a role is a data change, not a
code change to the engine. Keeping the seed in code makes first-run setup
zero-config and the catalog reviewable in a pull request.

Prerequisites encode "learn this before that": e.g. React depends on
TypeScript, REST APIs depend on Python and SQL. The engine topologically
sorts the roadmap so these edges are always respected.
"""
from __future__ import annotations

from dataclasses import dataclass

from .logic import SkillRequirement


@dataclass(frozen=True)
class RoleSeed:
    slug: str
    title: str
    description: str
    requirements: tuple[SkillRequirement, ...]


CATALOG: tuple[RoleSeed, ...] = (
    RoleSeed(
        slug="full-stack-intern",
        title="Full-Stack Software Engineering Intern",
        description="React/TypeScript frontend, Python API backend, SQL data layer.",
        requirements=(
            SkillRequirement("Git", 3, 3, hours_per_level=6),
            SkillRequirement("Python", 4, 5, hours_per_level=14),
            SkillRequirement("TypeScript", 3, 4, hours_per_level=12),
            SkillRequirement("SQL", 3, 4, hours_per_level=10),
            SkillRequirement(
                "React", 4, 5, prerequisites=("TypeScript",), hours_per_level=14
            ),
            SkillRequirement(
                "REST APIs", 4, 5, prerequisites=("Python", "SQL"), hours_per_level=12
            ),
            SkillRequirement(
                "Testing", 3, 3, prerequisites=("Python",), hours_per_level=10
            ),
        ),
    ),
    RoleSeed(
        slug="frontend-intern",
        title="Frontend Engineering Intern",
        description="Accessible, typed, component-driven web UI development.",
        requirements=(
            SkillRequirement("Git", 3, 3, hours_per_level=6),
            SkillRequirement("HTML & CSS", 4, 4, hours_per_level=10),
            SkillRequirement(
                "JavaScript", 4, 5, prerequisites=("HTML & CSS",), hours_per_level=14
            ),
            SkillRequirement(
                "TypeScript", 3, 4, prerequisites=("JavaScript",), hours_per_level=12
            ),
            SkillRequirement(
                "React", 4, 5, prerequisites=("TypeScript",), hours_per_level=14
            ),
            SkillRequirement(
                "Testing", 3, 3, prerequisites=("JavaScript",), hours_per_level=10
            ),
        ),
    ),
    RoleSeed(
        slug="backend-intern",
        title="Backend Engineering Intern",
        description="APIs, data modeling, and reliable server-side services.",
        requirements=(
            SkillRequirement("Git", 3, 3, hours_per_level=6),
            SkillRequirement("Python", 4, 5, hours_per_level=14),
            SkillRequirement("SQL", 4, 5, hours_per_level=10),
            SkillRequirement(
                "REST APIs", 4, 5, prerequisites=("Python", "SQL"), hours_per_level=12
            ),
            SkillRequirement(
                "Testing", 4, 4, prerequisites=("Python",), hours_per_level=10
            ),
            SkillRequirement(
                "Docker", 2, 2, prerequisites=("Git",), hours_per_level=8
            ),
        ),
    ),
    RoleSeed(
        slug="data-intern",
        title="Data Science / Analytics Intern",
        description="Python analysis, SQL querying, and clear data storytelling.",
        requirements=(
            SkillRequirement("Excel", 3, 2, hours_per_level=6),
            SkillRequirement("Python", 4, 5, hours_per_level=14),
            SkillRequirement("SQL", 4, 5, hours_per_level=10),
            SkillRequirement(
                "Statistics", 3, 4, prerequisites=("Python",), hours_per_level=14
            ),
            SkillRequirement(
                "Data Visualization",
                3,
                3,
                prerequisites=("SQL", "Statistics"),
                hours_per_level=10,
            ),
        ),
    ),
)
