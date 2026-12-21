"""Unit tests for the framework-independent engine (app.logic + app.catalog).

Run with zero third-party packages:  python3 -m unittest discover -s tests
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.catalog import CATALOG
from app.logic import (
    GapItem,
    SkillRequirement,
    analyze_gap,
    build_weekly_plan,
    order_by_prerequisites,
    progress_delta,
    readiness_percent,
)

FULL_STACK = next(r.requirements for r in CATALOG if r.slug == "full-stack-intern")


def gap(skill, priority, hours=12, prereqs=()):
    return GapItem(
        skill=skill, current_level=0, required_level=3, gap=3,
        priority_score=priority, estimated_hours=hours,
        suggested_weeks=2, prerequisites=list(prereqs),
    )


class TestAnalyzeGap(unittest.TestCase):
    def test_biggest_important_gap_first(self):
        reqs = [SkillRequirement("Python", 4, 5), SkillRequirement("Git", 3, 1)]
        gaps = analyze_gap(reqs, {"Python": 1, "Git": 0})
        self.assertEqual(gaps[0].skill, "Python")  # gap 3*5=15 beats 3*1=3
        self.assertEqual(gaps[0].suggested_weeks, 6)  # 36h at default 6h/week
        self.assertEqual(gaps[0].estimated_hours, 36)
        self.assertEqual([g.position for g in gaps], [1, 2])

    def test_met_skills_excluded_and_missing_counts_as_zero(self):
        gaps = analyze_gap(FULL_STACK, {"Python": 5})
        skills = [g.skill for g in gaps]
        self.assertNotIn("Python", skills)
        self.assertIn("React", skills)

    def test_all_requirements_met_returns_empty(self):
        levels = {r.name: r.required_level for r in FULL_STACK}
        self.assertEqual(analyze_gap(FULL_STACK, levels), [])

    def test_invalid_level_rejected(self):
        with self.assertRaises(ValueError):
            analyze_gap([SkillRequirement("SQL", 3, 4)], {"SQL": 9})

    def test_negative_and_bool_levels_rejected(self):
        for bad in (-1, True, 2.5):
            with self.assertRaises(ValueError):
                analyze_gap([SkillRequirement("SQL", 3, 4)], {"SQL": bad})

    def test_unknown_skill_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unknown skill"):
            analyze_gap([SkillRequirement("SQL", 3, 4)], {"Rust": 2})

    def test_invalid_requirement_rejected(self):
        with self.assertRaises(ValueError):
            analyze_gap([SkillRequirement("SQL", 9, 4)], {})
        with self.assertRaises(ValueError):
            analyze_gap([SkillRequirement("SQL", 3, 0)], {})

    def test_hours_per_week_scales_suggested_weeks(self):
        reqs = [SkillRequirement("Python", 4, 5, hours_per_level=10)]
        slow = analyze_gap(reqs, {"Python": 1}, hours_per_week=5)[0]
        fast = analyze_gap(reqs, {"Python": 1}, hours_per_week=15)[0]
        self.assertEqual(slow.estimated_hours, 30)
        self.assertEqual(slow.suggested_weeks, 6)
        self.assertEqual(fast.suggested_weeks, 2)

    def test_nonpositive_hours_per_week_rejected(self):
        with self.assertRaises(ValueError):
            analyze_gap([SkillRequirement("SQL", 3, 4)], {}, hours_per_week=0)


class TestPrerequisiteOrdering(unittest.TestCase):
    def test_prerequisite_beats_higher_priority_dependent(self):
        # React has the bigger priority score, but TypeScript must come first.
        items = [gap("React", 20, prereqs=["TypeScript"]), gap("TypeScript", 12)]
        ordered = order_by_prerequisites(items)
        self.assertEqual([i.skill for i in ordered], ["TypeScript", "React"])

    def test_catalog_roadmap_respects_every_edge(self):
        gaps = analyze_gap(FULL_STACK, {})  # everything is a gap
        position = {g.skill: g.position for g in gaps}
        for item in gaps:
            for prereq in item.prerequisites:
                self.assertLess(position[prereq], position[item.skill],
                                f"{prereq} must precede {item.skill}")

    def test_met_prerequisite_does_not_block(self):
        gaps = analyze_gap(FULL_STACK, {"TypeScript": 5, "Python": 5, "SQL": 5})
        skills = [g.skill for g in gaps]
        self.assertIn("React", skills)
        self.assertNotIn("TypeScript", skills)

    def test_priority_breaks_ties_among_ready_skills(self):
        items = [gap("Git", 9), gap("Python", 20), gap("SQL", 12)]
        ordered = order_by_prerequisites(items)
        self.assertEqual([i.skill for i in ordered], ["Python", "SQL", "Git"])

    def test_cycle_detected_and_named(self):
        items = [gap("A", 1, prereqs=["B"]), gap("B", 1, prereqs=["A"])]
        with self.assertRaisesRegex(ValueError, "cycle.*A.*B"):
            order_by_prerequisites(items)

    def test_self_prerequisite_rejected(self):
        req = SkillRequirement("React", 4, 5, prerequisites=("React",))
        with self.assertRaises(ValueError):
            analyze_gap([req], {})

    def test_every_catalog_role_is_acyclic(self):
        for role in CATALOG:
            gaps = analyze_gap(role.requirements, {})
            self.assertEqual(len(gaps), len(role.requirements), role.slug)


class TestWeeklyPlan(unittest.TestCase):
    def test_plan_packs_hours_and_splits_across_weeks(self):
        items = [gap("Python", 20, hours=10), gap("React", 15, hours=8)]
        plan = build_weekly_plan(items, hours_per_week=6)
        self.assertEqual(len(plan), 3)  # 18h / 6h
        self.assertEqual([w.total_hours for w in plan], [6, 6, 6])
        self.assertEqual(sum(w.total_hours for w in plan), 18)
        # Python occupies weeks 1-2 before React starts (sequential order).
        self.assertEqual(plan[0].allocations[0].skill, "Python")
        week2_skills = [a.skill for a in plan[1].allocations]
        self.assertEqual(week2_skills, ["Python", "React"])

    def test_last_week_may_be_partial(self):
        plan = build_weekly_plan([gap("Git", 9, hours=10)], hours_per_week=6)
        self.assertEqual([w.total_hours for w in plan], [6, 4])

    def test_empty_roadmap_empty_plan(self):
        self.assertEqual(build_weekly_plan([], hours_per_week=6), [])

    def test_full_catalog_plan_totals_match_roadmap(self):
        gaps = analyze_gap(FULL_STACK, {"Python": 2, "Git": 3}, hours_per_week=8)
        plan = build_weekly_plan(gaps, hours_per_week=8)
        self.assertEqual(sum(w.total_hours for w in plan),
                         sum(g.estimated_hours for g in gaps))
        self.assertTrue(all(w.total_hours <= 8 for w in plan))

    def test_invalid_hours_rejected(self):
        with self.assertRaises(ValueError):
            build_weekly_plan([gap("Git", 9)], hours_per_week=0)


class TestReadiness(unittest.TestCase):
    def test_full_and_empty(self):
        reqs = [SkillRequirement("Python", 4, 5)]
        self.assertEqual(readiness_percent(reqs, {"Python": 4}), 100.0)
        self.assertEqual(readiness_percent(reqs, {}), 0.0)

    def test_overqualification_capped(self):
        reqs = [SkillRequirement("Python", 2, 5), SkillRequirement("SQL", 4, 5)]
        # Python capped at 2: (2*5 + 0) / (2*5 + 4*5) = 33.3%
        self.assertEqual(readiness_percent(reqs, {"Python": 5}), 33.3)

    def test_importance_weighting(self):
        reqs = [SkillRequirement("Python", 4, 5), SkillRequirement("Git", 4, 1)]
        # Python done, Git not: 20 / 24 = 83.3% (not a flat 50%).
        self.assertEqual(readiness_percent(reqs, {"Python": 4}), 83.3)

    def test_no_requirements_is_fully_ready(self):
        self.assertEqual(readiness_percent([], {}), 100.0)


class TestProgressDelta(unittest.TestCase):
    def test_delta_signs_and_none(self):
        self.assertEqual(progress_delta(60.0, 45.0), 15.0)
        self.assertEqual(progress_delta(40.0, 45.0), -5.0)
        self.assertIsNone(progress_delta(60.0, None))


if __name__ == "__main__":
    unittest.main()
