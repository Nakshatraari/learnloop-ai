"""Persistence tests for the SQLite repository (app.db). Stdlib only."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.catalog import CATALOG
from app.db import Repository
from app.logic import analyze_gap, readiness_percent


class RepositoryTestCase(unittest.TestCase):
    def setUp(self):
        self.repo = Repository(":memory:")
        self.repo.initialize()

    def save(self, role="full-stack-intern", levels=None, hours=6):
        levels = levels or {"Python": 2, "React": 1}
        reqs = self.repo.get_requirements(role)
        roadmap = analyze_gap(reqs, levels, hours)
        readiness = readiness_percent(reqs, levels)
        return self.repo.save_assessment(role, readiness, hours, levels, roadmap)


class TestSeeding(RepositoryTestCase):
    def test_catalog_seeded_into_db(self):
        roles = self.repo.list_roles()
        self.assertEqual([r["slug"] for r in roles],
                         sorted(r.slug for r in CATALOG))
        full_stack = next(r for r in roles if r["slug"] == "full-stack-intern")
        react = next(s for s in full_stack["skills"] if s["name"] == "React")
        self.assertEqual(react["prerequisites"], ["TypeScript"])
        self.assertEqual(react["required_level"], 4)

    def test_seed_is_idempotent(self):
        self.repo.initialize()
        self.repo.initialize()
        self.assertEqual(len(self.repo.list_roles()), len(CATALOG))
        health = self.repo.health()
        self.assertEqual(health["roles_seeded"], len(CATALOG))

    def test_unknown_role_returns_none(self):
        self.assertIsNone(self.repo.get_role("nope"))
        self.assertIsNone(self.repo.get_requirements("nope"))


class TestAssessments(RepositoryTestCase):
    def test_save_and_retrieve_round_trip(self):
        saved = self.save(levels={"Python": 3, "React": 2, "SQL": 2})
        self.assertIsNone(saved["progress"])  # first assessment: no predecessor
        detail = self.repo.get_assessment(saved["id"])
        self.assertEqual(detail["role"], "full-stack-intern")
        self.assertEqual(detail["current_levels"]["Python"], 3)
        self.assertTrue(detail["roadmap"])
        positions = [i["position"] for i in detail["roadmap"]]
        self.assertEqual(positions, sorted(positions))
        react = next(i for i in detail["roadmap"] if i["skill"] == "React")
        self.assertEqual(react["prerequisites"], ["TypeScript"])

    def test_progress_delta_vs_previous_same_role(self):
        first = self.save(levels={"Python": 1})
        second = self.save(levels={"Python": 4, "React": 4, "TypeScript": 3,
                                   "SQL": 3, "REST APIs": 4, "Testing": 3, "Git": 3})
        self.assertEqual(second["progress"]["previous_assessment_id"], first["id"])
        self.assertGreater(second["progress"]["delta_percent"], 0)
        detail = self.repo.get_assessment(second["id"])
        self.assertEqual(detail["readiness_percent"], 100.0)
        self.assertEqual(detail["roadmap"], [])

    def test_delta_ignores_other_roles(self):
        self.save(role="data-intern", levels={"Python": 4, "SQL": 4})
        saved = self.save(role="full-stack-intern", levels={"Python": 1})
        self.assertIsNone(saved["progress"])

    def test_history_newest_first_with_deltas_and_filter(self):
        self.save(levels={"Python": 1})
        self.save(role="data-intern", levels={"Python": 2})
        self.save(levels={"Python": 3})
        history = self.repo.list_assessments()
        self.assertEqual(len(history), 3)
        self.assertEqual([h["id"] for h in history],
                         sorted((h["id"] for h in history), reverse=True))
        newest = history[0]
        self.assertIsNotNone(newest["progress"])
        only_fs = self.repo.list_assessments(role_slug="full-stack-intern")
        self.assertEqual(len(only_fs), 2)
        self.assertTrue(all(h["role"] == "full-stack-intern" for h in only_fs))

    def test_delete_assessment(self):
        saved = self.save()
        self.assertTrue(self.repo.delete_assessment(saved["id"]))
        self.assertIsNone(self.repo.get_assessment(saved["id"]))
        self.assertFalse(self.repo.delete_assessment(saved["id"]))

    def test_save_unknown_role_raises(self):
        with self.assertRaises(ValueError):
            self.repo.save_assessment("nope", 50.0, 6, {}, [])


class TestFileBackedPersistence(unittest.TestCase):
    def test_history_survives_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "nested", "learnloop.db")
            repo = Repository(path)
            reqs = repo.get_requirements("full-stack-intern")
            levels = {"Python": 2}
            repo.save_assessment("full-stack-intern",
                                 readiness_percent(reqs, levels), 6, levels,
                                 analyze_gap(reqs, levels, 6))
            reopened = Repository(path)
            self.assertEqual(len(reopened.list_assessments()), 1)
            self.assertEqual(reopened.health()["assessments_saved"], 1)


if __name__ == "__main__":
    unittest.main()
