"""API tests via FastAPI's TestClient against a throwaway database.

Requires dev deps:  pip install -r requirements-dev.txt
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

try:
    from fastapi.testclient import TestClient
    from app.main import create_app
    HAS_FASTAPI = True
except ImportError:  # logic/repository tests still run without FastAPI
    HAS_FASTAPI = False


@unittest.skipUnless(HAS_FASTAPI, "fastapi/httpx not installed (requirements-dev.txt)")
class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.tmp.name, "test.db")
        self.client = TestClient(create_app(db_path))

    def tearDown(self):
        self.tmp.cleanup()

    def analyze(self, **overrides):
        payload = {
            "role": "full-stack-intern",
            "current_levels": {"Python": 3, "React": 2, "SQL": 2},
            "hours_per_week": 6,
        }
        payload.update(overrides)
        return self.client.post("/analyze", json=payload)


class TestMetaAndCatalog(ApiTestCase):
    def test_health_reports_db_and_seed(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["database"], "ok")
        self.assertGreaterEqual(body["roles_seeded"], 4)

    def test_roles_listed_with_skills_and_prerequisites(self):
        res = self.client.get("/roles")
        self.assertEqual(res.status_code, 200)
        slugs = [r["slug"] for r in res.json()]
        self.assertIn("full-stack-intern", slugs)
        full_stack = next(r for r in res.json() if r["slug"] == "full-stack-intern")
        react = next(s for s in full_stack["skills"] if s["name"] == "React")
        self.assertEqual(react["prerequisites"], ["TypeScript"])

    def test_single_role_and_unknown_role(self):
        self.assertEqual(self.client.get("/roles/data-intern").status_code, 200)
        res = self.client.get("/roles/nope")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(res.json()["error"]["code"], "role_not_found")

    def test_openapi_docs_available(self):
        res = self.client.get("/openapi.json")
        self.assertEqual(res.status_code, 200)
        self.assertIn("/analyze", res.json()["paths"])

    def test_cors_allows_local_frontend(self):
        res = self.client.get(
            "/health", headers={"Origin": "http://localhost:5173"}
        )
        self.assertEqual(
            res.headers.get("access-control-allow-origin"),
            "http://localhost:5173",
        )


class TestAnalyze(ApiTestCase):
    def test_analyze_returns_ordered_roadmap_and_weekly_plan(self):
        res = self.analyze()
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertIsNotNone(body["assessment_id"])
        self.assertGreater(body["readiness_percent"], 0)
        self.assertLess(body["readiness_percent"], 100)
        positions = {i["skill"]: i["position"] for i in body["roadmap"]}
        if "TypeScript" in positions and "React" in positions:
            self.assertLess(positions["TypeScript"], positions["React"])
        self.assertEqual(body["total_weeks"], len(body["weekly_plan"]))
        self.assertEqual(
            sum(w["total_hours"] for w in body["weekly_plan"]),
            body["total_estimated_hours"],
        )
        self.assertTrue(all(w["total_hours"] <= 6 for w in body["weekly_plan"]))
        self.assertIsNone(body["progress"])  # first saved assessment

    def test_second_assessment_reports_progress_delta(self):
        self.analyze(current_levels={"Python": 1})
        res = self.analyze(current_levels={
            "Python": 4, "React": 4, "TypeScript": 3, "SQL": 3,
            "REST APIs": 4, "Testing": 3, "Git": 3,
        })
        body = res.json()
        self.assertEqual(body["readiness_percent"], 100.0)
        self.assertEqual(body["roadmap"], [])
        self.assertEqual(body["weekly_plan"], [])
        self.assertGreater(body["progress"]["delta_percent"], 0)

    def test_preview_mode_does_not_save(self):
        res = self.analyze(save=False)
        self.assertIsNone(res.json()["assessment_id"])
        self.assertEqual(self.client.get("/assessments").json(), [])

    def test_unknown_role_404_envelope(self):
        res = self.analyze(role="nope")
        self.assertEqual(res.status_code, 404)
        error = res.json()["error"]
        self.assertEqual(error["code"], "role_not_found")
        self.assertIn("message", error)

    def test_unknown_skill_422_envelope(self):
        res = self.analyze(current_levels={"Rust": 3})
        self.assertEqual(res.status_code, 422)
        self.assertEqual(res.json()["error"]["code"], "invalid_input")

    def test_out_of_range_level_422(self):
        res = self.analyze(current_levels={"Python": 9})
        self.assertEqual(res.status_code, 422)
        self.assertEqual(res.json()["error"]["code"], "validation_error")
        self.assertTrue(res.json()["error"]["details"])

    def test_invalid_hours_per_week_422(self):
        for bad in (0, -3, 100):
            res = self.analyze(hours_per_week=bad)
            self.assertEqual(res.status_code, 422, bad)


class TestHistory(ApiTestCase):
    def test_history_detail_and_delete_flow(self):
        first = self.analyze(current_levels={"Python": 1}).json()
        second = self.analyze(current_levels={"Python": 3}).json()

        history = self.client.get("/assessments").json()
        self.assertEqual([h["id"] for h in history],
                         [second["assessment_id"], first["assessment_id"]])
        self.assertIsNotNone(history[0]["progress"])

        filtered = self.client.get(
            "/assessments", params={"role": "data-intern"}
        ).json()
        self.assertEqual(filtered, [])

        detail = self.client.get(f"/assessments/{second['assessment_id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["current_levels"]["Python"], 3)
        self.assertTrue(detail.json()["weekly_plan"])

        deleted = self.client.delete(f"/assessments/{second['assessment_id']}")
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(
            self.client.get(f"/assessments/{second['assessment_id']}").status_code,
            404,
        )

    def test_unknown_assessment_404_envelope(self):
        res = self.client.get("/assessments/9999")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(res.json()["error"]["code"], "assessment_not_found")
        res = self.client.delete("/assessments/9999")
        self.assertEqual(res.status_code, 404)

    def test_history_unknown_role_filter_404(self):
        res = self.client.get("/assessments", params={"role": "nope"})
        self.assertEqual(res.status_code, 404)


if __name__ == "__main__":
    unittest.main()
