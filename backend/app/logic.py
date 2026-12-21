"""Core skill-gap engine for LearnLoop AI.

Framework-independent on purpose: the FastAPI layer (``main.py``) and the
SQLite repository (``db.py``) are thin wrappers around this module, so the
scoring and scheduling logic can be unit-tested with plain ``unittest`` —
no server, no database, no third-party packages.

Honesty note: the "AI" in the project name is aspirational branding. The
engine is deliberately **deterministic and explainable** — weighted gap
scoring plus a prerequisite graph — not a machine-learning model. Every
number it produces can be traced back to a formula in this file, which is
exactly what makes it defensible in an interview.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

MIN_LEVEL, MAX_LEVEL = 0, 5
DEFAULT_HOURS_PER_LEVEL = 12
DEFAULT_HOURS_PER_WEEK = 6


@dataclass(frozen=True)
class SkillRequirement:
    """What a target role expects for one skill."""

    name: str
    required_level: int  # 0-5
    importance: int  # 1-5, how much this skill matters for the role
    prerequisites: tuple[str, ...] = ()
    hours_per_level: int = DEFAULT_HOURS_PER_LEVEL  # focused study hours per level gained

    def validate(self) -> None:
        if not MIN_LEVEL <= self.required_level <= MAX_LEVEL:
            raise ValueError(f"required_level for {self.name} must be 0-5")
        if not 1 <= self.importance <= 5:
            raise ValueError(f"importance for {self.name} must be 1-5")
        if self.hours_per_level <= 0:
            raise ValueError(f"hours_per_level for {self.name} must be positive")
        if self.name in self.prerequisites:
            raise ValueError(f"{self.name} cannot be its own prerequisite")


@dataclass
class GapItem:
    """One skill the learner still needs to build, in roadmap order."""

    skill: str
    current_level: int
    required_level: int
    gap: int
    priority_score: float
    estimated_hours: int
    suggested_weeks: int
    prerequisites: list[str] = field(default_factory=list)
    position: int = 0  # 1-based slot in the final roadmap


@dataclass
class WeekAllocation:
    skill: str
    hours: float


@dataclass
class WeekPlan:
    week: int  # 1-based
    allocations: list[WeekAllocation]
    total_hours: float


def _validate_levels(requirements, current_levels) -> None:
    known = {r.name for r in requirements}
    unknown = sorted(set(current_levels) - known)
    if unknown:
        raise ValueError(f"Unknown skill(s) for this role: {', '.join(unknown)}")
    for req in requirements:
        req.validate()
        current = current_levels.get(req.name, 0)
        if isinstance(current, bool) or not isinstance(current, int):
            raise ValueError(f"current level for {req.name} must be an integer 0-5")
        if not MIN_LEVEL <= current <= MAX_LEVEL:
            raise ValueError(f"current level for {req.name} must be 0-5")


def order_by_prerequisites(items: list[GapItem]) -> list[GapItem]:
    """Topologically order gap items so prerequisites come first.

    Kahn's algorithm with a priority tie-breaker: among the skills whose
    prerequisites are already satisfied (met, or scheduled earlier in the
    roadmap), the highest ``priority_score`` goes next. That keeps the
    roadmap both *learnable* (you never hit React before TypeScript) and
    *impact-ordered* wherever the graph leaves freedom.

    Prerequisites that are not themselves gap items (already at the
    required level, or not part of this role) count as satisfied.

    Raises ``ValueError`` if the prerequisite graph contains a cycle,
    naming the skills stuck in it — cycle-safe by construction, since
    Kahn's algorithm simply runs out of ready nodes.
    """
    by_skill = {item.skill: item for item in items}
    pending = dict(by_skill)
    ordered: list[GapItem] = []
    scheduled: set[str] = set()

    while pending:
        ready = [
            item
            for item in pending.values()
            if all(p in scheduled or p not in by_skill for p in item.prerequisites)
        ]
        if not ready:
            stuck = ", ".join(sorted(pending))
            raise ValueError(f"Prerequisite cycle detected involving: {stuck}")
        ready.sort(key=lambda i: (-i.priority_score, i.skill))
        chosen = ready[0]
        ordered.append(chosen)
        scheduled.add(chosen.skill)
        del pending[chosen.skill]

    for index, item in enumerate(ordered, start=1):
        item.position = index
    return ordered


def analyze_gap(requirements, current_levels, hours_per_week=DEFAULT_HOURS_PER_WEEK):
    """Return gap items in roadmap order (prerequisites first, then priority).

    ``priority_score = gap * importance`` — a big gap in a critical skill
    outranks a big gap in a minor one. ``estimated_hours`` is
    ``gap * hours_per_level`` for that skill; ``suggested_weeks`` spreads
    those hours over the learner's weekly budget. Skills already at or
    above the required level are excluded.
    """
    if hours_per_week <= 0:
        raise ValueError("hours_per_week must be positive")
    _validate_levels(requirements, current_levels)

    items = []
    for req in requirements:
        current = current_levels.get(req.name, 0)
        gap = req.required_level - current
        if gap <= 0:
            continue
        estimated_hours = gap * req.hours_per_level
        items.append(
            GapItem(
                skill=req.name,
                current_level=current,
                required_level=req.required_level,
                gap=gap,
                priority_score=round(gap * req.importance, 2),
                estimated_hours=estimated_hours,
                suggested_weeks=max(1, math.ceil(estimated_hours / hours_per_week)),
                prerequisites=list(req.prerequisites),
            )
        )
    return order_by_prerequisites(items)


def build_weekly_plan(items: list[GapItem], hours_per_week: float) -> list[WeekPlan]:
    """Pack the ordered roadmap into a week-by-week study plan.

    Skills are studied sequentially in roadmap order — a dependent skill
    never starts before its prerequisite finishes — and a skill's hours may
    split across a week boundary. Each week is filled up to
    ``hours_per_week`` except possibly the last.
    """
    if hours_per_week <= 0:
        raise ValueError("hours_per_week must be positive")

    plan: list[WeekPlan] = []
    week_allocations: list[WeekAllocation] = []
    remaining_in_week = float(hours_per_week)

    def close_week() -> None:
        nonlocal week_allocations, remaining_in_week
        if week_allocations:
            plan.append(
                WeekPlan(
                    week=len(plan) + 1,
                    allocations=week_allocations,
                    total_hours=round(sum(a.hours for a in week_allocations), 2),
                )
            )
        week_allocations = []
        remaining_in_week = float(hours_per_week)

    for item in items:
        hours_left = float(item.estimated_hours)
        while hours_left > 0:
            take = min(hours_left, remaining_in_week)
            week_allocations.append(WeekAllocation(skill=item.skill, hours=round(take, 2)))
            hours_left -= take
            remaining_in_week -= take
            if remaining_in_week <= 0:
                close_week()
    close_week()
    return plan


def readiness_percent(requirements, current_levels) -> float:
    """Importance-weighted readiness, 0-100.

    ``sum(min(current, required) * importance) / sum(required * importance)``.
    The ``min`` cap means over-qualifying in one skill cannot mask a gap in
    another.
    """
    _validate_levels(requirements, current_levels)
    total = sum(r.required_level * r.importance for r in requirements)
    if total == 0:
        return 100.0
    earned = sum(
        min(current_levels.get(r.name, 0), r.required_level) * r.importance
        for r in requirements
    )
    return round(100.0 * earned / total, 1)


def progress_delta(current_readiness: float, previous_readiness: float | None):
    """Signed readiness change vs. the previous assessment, or ``None``."""
    if previous_readiness is None:
        return None
    return round(current_readiness - previous_readiness, 1)
