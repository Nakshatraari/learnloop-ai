"""LearnLoop AI API — FastAPI layer over ``app.logic`` + ``app.db``.

Design rules:
- The engine (``logic.py``) owns all scoring/scheduling math; this module
  only validates input, maps errors to HTTP, and shapes responses.
- Every error uses one envelope: ``{"error": {"code", "message", "details"}}``
  so the frontend has exactly one error shape to parse.
- ``create_app()`` is a factory so tests can point the app at a throwaway
  database; ``uvicorn app.main:app`` uses the environment-configured path.
"""
from __future__ import annotations

import os
from dataclasses import asdict
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from pydantic import BaseModel, Field

from .db import Repository
from .logic import GapItem, analyze_gap, build_weekly_plan, readiness_percent

VERSION = "1.0.0"
Level = Annotated[int, Field(ge=0, le=5)]


# --------------------------------------------------------------------------- #
# Schemas
# --------------------------------------------------------------------------- #
class AnalyzeRequest(BaseModel):
    role: str = Field(
        pattern=r"^[a-z0-9][a-z0-9-]*$",
        examples=["full-stack-intern"],
        description="Target role slug from GET /roles",
    )
    current_levels: dict[str, Level] = Field(
        default_factory=dict,
        description="Skill name -> self-rated level 0-5. Omitted skills count as 0.",
        examples=[{"Python": 3, "React": 2, "SQL": 2}],
    )
    hours_per_week: float = Field(
        default=6, gt=0, le=40, description="Weekly study budget used for the plan"
    )
    save: bool = Field(
        default=True,
        description="Persist this assessment to history (false = preview only)",
    )


class SkillOut(BaseModel):
    name: str
    required_level: int
    importance: int
    hours_per_level: int
    prerequisites: list[str]


class RoleOut(BaseModel):
    slug: str
    title: str
    description: str
    skills: list[SkillOut]


class RoadmapItemOut(BaseModel):
    position: int
    skill: str
    current_level: int
    required_level: int
    gap: int
    priority_score: float
    estimated_hours: int
    suggested_weeks: int
    prerequisites: list[str]


class WeekAllocationOut(BaseModel):
    skill: str
    hours: float


class WeekPlanOut(BaseModel):
    week: int
    allocations: list[WeekAllocationOut]
    total_hours: float


class ProgressOut(BaseModel):
    previous_assessment_id: int
    previous_readiness_percent: float
    delta_percent: float


class AnalyzeResponse(BaseModel):
    assessment_id: int | None
    role: str
    role_title: str
    readiness_percent: float
    hours_per_week: float
    roadmap: list[RoadmapItemOut]
    weekly_plan: list[WeekPlanOut]
    total_estimated_hours: int
    total_weeks: int
    progress: ProgressOut | None
    created_at: str | None


class AssessmentSummaryOut(BaseModel):
    id: int
    role: str
    role_title: str
    readiness_percent: float
    hours_per_week: float
    total_estimated_hours: int
    created_at: str
    progress: ProgressOut | None


class AssessmentDetailOut(AssessmentSummaryOut):
    current_levels: dict[str, int]
    roadmap: list[RoadmapItemOut]
    weekly_plan: list[WeekPlanOut]
    total_weeks: int


class HealthOut(BaseModel):
    status: str
    version: str
    database: str
    roles_seeded: int
    assessments_saved: int


# --------------------------------------------------------------------------- #
# Error envelope
# --------------------------------------------------------------------------- #
def _error(status: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "details": details}},
    )


class ApiError(HTTPException):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(status_code=status, detail=message)
        self.code = code


# --------------------------------------------------------------------------- #
# App factory
# --------------------------------------------------------------------------- #
def create_app(db_path: str | None = None) -> FastAPI:
    app = FastAPI(
        title="LearnLoop AI",
        version=VERSION,
        description=(
            "Deterministic, explainable skill-gap analysis: weighted readiness, "
            "a prerequisite-ordered study roadmap, a week-by-week plan, and "
            "saved assessment history with progress deltas."
        ),
    )
    repo = Repository(db_path)
    app.state.repo = repo

    origins = [
        o.strip()
        for o in os.environ.get(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return _error(exc.status_code, exc.code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        details = [
            {"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]}
            for e in exc.errors()
        ]
        return _error(422, "validation_error", "Request validation failed", details)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException):
        # ApiError has its own handler above; this covers unmatched routes
        # and framework-raised errors so they share the same envelope.
        code = "not_found" if exc.status_code == 404 else "http_error"
        return _error(exc.status_code, code, str(exc.detail))

    def get_repo() -> Repository:
        repo.initialize()
        return repo

    # ------------------------------------------------------------------ #
    @app.get("/health", response_model=HealthOut, tags=["meta"],
             summary="Service + database health")
    def health(r: Repository = Depends(get_repo)):
        return {"status": "ok", "version": VERSION, **r.health()}

    @app.get("/roles", response_model=list[RoleOut], tags=["catalog"],
             summary="List target roles with skill requirements")
    def list_roles(r: Repository = Depends(get_repo)):
        return r.list_roles()

    @app.get("/roles/{slug}", response_model=RoleOut, tags=["catalog"],
             summary="One target role by slug")
    def get_role(slug: str, r: Repository = Depends(get_repo)):
        role = r.get_role(slug)
        if role is None:
            raise ApiError(404, "role_not_found", f"Unknown role: {slug}")
        return role

    @app.post("/analyze", response_model=AnalyzeResponse, tags=["analysis"],
              summary="Analyze skill gaps, build roadmap, save to history")
    def analyze(req: AnalyzeRequest, r: Repository = Depends(get_repo)):
        role = r.get_role(req.role)
        if role is None:
            raise ApiError(404, "role_not_found", f"Unknown role: {req.role}")
        requirements = r.get_requirements(req.role)
        try:
            roadmap = analyze_gap(requirements, req.current_levels, req.hours_per_week)
            readiness = readiness_percent(requirements, req.current_levels)
        except ValueError as exc:
            raise ApiError(422, "invalid_input", str(exc)) from exc

        weekly_plan = build_weekly_plan(roadmap, req.hours_per_week)
        saved = (
            r.save_assessment(
                req.role, readiness, req.hours_per_week, req.current_levels, roadmap
            )
            if req.save
            else None
        )
        return {
            "assessment_id": saved["id"] if saved else None,
            "role": req.role,
            "role_title": role["title"],
            "readiness_percent": readiness,
            "hours_per_week": req.hours_per_week,
            "roadmap": [asdict(item) for item in roadmap],
            "weekly_plan": [asdict(week) for week in weekly_plan],
            "total_estimated_hours": sum(i.estimated_hours for i in roadmap),
            "total_weeks": len(weekly_plan),
            "progress": saved["progress"] if saved else None,
            "created_at": saved["created_at"] if saved else None,
        }

    @app.get("/assessments", response_model=list[AssessmentSummaryOut],
             tags=["history"], summary="Saved assessment history (newest first)")
    def list_assessments(
        role: str | None = Query(default=None, description="Filter by role slug"),
        limit: int = Query(default=50, ge=1, le=200),
        r: Repository = Depends(get_repo),
    ):
        if role is not None and r.get_role(role) is None:
            raise ApiError(404, "role_not_found", f"Unknown role: {role}")
        return r.list_assessments(role_slug=role, limit=limit)

    @app.get("/assessments/{assessment_id}", response_model=AssessmentDetailOut,
             tags=["history"], summary="One saved assessment with roadmap + plan")
    def get_assessment(assessment_id: int, r: Repository = Depends(get_repo)):
        detail = r.get_assessment(assessment_id)
        if detail is None:
            raise ApiError(404, "assessment_not_found",
                           f"Unknown assessment: {assessment_id}")
        # Recompute the weekly plan deterministically from the stored roadmap.
        items = [
            GapItem(
                skill=i["skill"], current_level=i["current_level"],
                required_level=i["required_level"], gap=i["gap"],
                priority_score=i["priority_score"],
                estimated_hours=i["estimated_hours"],
                suggested_weeks=i["suggested_weeks"],
                prerequisites=i["prerequisites"], position=i["position"],
            )
            for i in detail["roadmap"]
        ]
        weekly_plan = build_weekly_plan(items, detail["hours_per_week"])
        detail["weekly_plan"] = [asdict(w) for w in weekly_plan]
        detail["total_weeks"] = len(weekly_plan)
        return detail

    @app.delete("/assessments/{assessment_id}", status_code=204, tags=["history"],
                summary="Delete a saved assessment")
    def delete_assessment(assessment_id: int, r: Repository = Depends(get_repo)):
        if not r.delete_assessment(assessment_id):
            raise ApiError(404, "assessment_not_found",
                           f"Unknown assessment: {assessment_id}")
        return JSONResponse(status_code=204, content=None)

    return app


app = create_app()
