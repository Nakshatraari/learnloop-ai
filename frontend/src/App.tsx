import { useCallback, useEffect, useMemo, useState } from "react";
import {
  analyzeSkillGap,
  deleteAssessment,
  fetchAssessment,
  fetchHistory,
  fetchRoles,
} from "./api";
import {
  HistoryList,
  LEVEL_LABELS,
  ProgressBadge,
  ReadinessRing,
  RoadmapTimeline,
  SkillBars,
  WeeklyPlanView,
} from "./components";
import type {
  AnalyzeResponse,
  AssessmentSummary,
  Role,
} from "./types";

export default function App() {
  const [roles, setRoles] = useState<Role[]>([]);
  const [roleSlug, setRoleSlug] = useState<string>("");
  const [levels, setLevels] = useState<Record<string, number>>({});
  const [hoursPerWeek, setHoursPerWeek] = useState(6);
  const [result, setResult] = useState<AnalyzeResponse | null>(null);
  const [resultLevels, setResultLevels] = useState<Record<string, number>>({});
  const [history, setHistory] = useState<AssessmentSummary[]>([]);
  const [loadingRoles, setLoadingRoles] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const role = useMemo(
    () => roles.find((r) => r.slug === roleSlug) ?? null,
    [roles, roleSlug],
  );

  const refreshHistory = useCallback(async () => {
    try {
      setHistory(await fetchHistory());
    } catch {
      /* history is secondary — the main error surface covers API outages */
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const fetched = await fetchRoles();
        if (cancelled) return;
        setRoles(fetched);
        if (fetched.length > 0) setRoleSlug(fetched[0].slug);
        await refreshHistory();
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof Error ? e.message : "Failed to load roles");
        }
      } finally {
        if (!cancelled) setLoadingRoles(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [refreshHistory]);

  function selectRole(slug: string) {
    setRoleSlug(slug);
    setLevels({});
    setResult(null);
    setError(null);
  }

  async function onAnalyze() {
    if (!role) return;
    setAnalyzing(true);
    setError(null);
    try {
      const response = await analyzeSkillGap(role.slug, levels, hoursPerWeek);
      setResult(response);
      setResultLevels({ ...levels });
      await refreshHistory();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setAnalyzing(false);
    }
  }

  async function onSelectHistory(id: number) {
    setError(null);
    try {
      const detail = await fetchAssessment(id);
      setRoleSlug(detail.role);
      setLevels(detail.current_levels);
      setHoursPerWeek(detail.hours_per_week);
      setResultLevels(detail.current_levels);
      setResult({
        assessment_id: detail.id,
        role: detail.role,
        role_title: detail.role_title,
        readiness_percent: detail.readiness_percent,
        hours_per_week: detail.hours_per_week,
        roadmap: detail.roadmap,
        weekly_plan: detail.weekly_plan,
        total_estimated_hours: detail.total_estimated_hours,
        total_weeks: detail.total_weeks,
        progress: detail.progress,
        created_at: detail.created_at,
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load assessment");
    }
  }

  async function onDeleteHistory(id: number) {
    try {
      await deleteAssessment(id);
      if (result?.assessment_id === id) setResult(null);
      await refreshHistory();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not delete assessment");
    }
  }

  return (
    <div className="page">
      <header className="hero">
        <h1>LearnLoop AI</h1>
        <p>
          Pick a target role, rate your skills honestly, and get a
          prerequisite-ordered study roadmap with a week-by-week plan —
          plus a readiness score you can watch climb over time.
        </p>
      </header>

      {error && (
        <div className="alert" role="alert">
          {error}
        </div>
      )}

      <main className="layout">
        <section className="card" aria-labelledby="setup-heading">
          <h2 id="setup-heading">1 · Target role &amp; your levels</h2>

          {loadingRoles ? (
            <p className="empty-state" aria-live="polite">
              Loading roles from the API…
            </p>
          ) : roles.length === 0 ? (
            <p className="empty-state">
              No roles available. Start the backend, then reload this page.
            </p>
          ) : (
            <>
              <div className="role-grid" role="radiogroup" aria-label="Target role">
                {roles.map((r) => (
                  <button
                    key={r.slug}
                    type="button"
                    role="radio"
                    aria-checked={r.slug === roleSlug}
                    className={`role-card${r.slug === roleSlug ? " selected" : ""}`}
                    onClick={() => selectRole(r.slug)}
                  >
                    <strong>{r.title}</strong>
                    <span>{r.description}</span>
                  </button>
                ))}
              </div>

              {role && (
                <div className="sliders">
                  {role.skills.map((skill) => {
                    const value = levels[skill.name] ?? 0;
                    const inputId = `skill-${skill.name.replace(/\W+/g, "-")}`;
                    return (
                      <div className="slider-row" key={skill.name}>
                        <label htmlFor={inputId}>
                          {skill.name}
                          <span className="muted">
                            {" "}
                            · role expects {skill.required_level}
                            {skill.prerequisites.length > 0 &&
                              ` · after ${skill.prerequisites.join(", ")}`}
                          </span>
                        </label>
                        <div className="slider-controls">
                          <input
                            id={inputId}
                            type="range"
                            min={0}
                            max={5}
                            step={1}
                            value={value}
                            aria-valuetext={`${value} — ${LEVEL_LABELS[value]}`}
                            onChange={(e) =>
                              setLevels({
                                ...levels,
                                [skill.name]: Number(e.target.value),
                              })
                            }
                          />
                          <output htmlFor={inputId} className="slider-value">
                            {value} · {LEVEL_LABELS[value]}
                          </output>
                        </div>
                      </div>
                    );
                  })}

                  <div className="slider-row">
                    <label htmlFor="hours-per-week">
                      Study budget
                      <span className="muted"> · hours per week</span>
                    </label>
                    <div className="slider-controls">
                      <input
                        id="hours-per-week"
                        type="range"
                        min={1}
                        max={20}
                        step={1}
                        value={hoursPerWeek}
                        onChange={(e) => setHoursPerWeek(Number(e.target.value))}
                      />
                      <output htmlFor="hours-per-week" className="slider-value">
                        {hoursPerWeek}h / week
                      </output>
                    </div>
                  </div>

                  <button
                    type="button"
                    className="primary-button"
                    onClick={onAnalyze}
                    disabled={analyzing}
                  >
                    {analyzing ? "Building your roadmap…" : "Build my roadmap"}
                  </button>
                </div>
              )}
            </>
          )}
        </section>

        <section className="card" aria-labelledby="result-heading" aria-live="polite">
          <h2 id="result-heading">2 · Readiness &amp; roadmap</h2>
          {!result ? (
            <p className="empty-state">
              Your readiness score, ordered roadmap, and weekly plan will
              appear here after you run an analysis.
            </p>
          ) : (
            <>
              <div className="result-summary">
                <ReadinessRing percent={result.readiness_percent} />
                <div>
                  <p className="result-role">{result.role_title}</p>
                  <ProgressBadge progress={result.progress} />
                  <p className="muted">
                    {result.total_estimated_hours} estimated study hours ·{" "}
                    {result.total_weeks} week{result.total_weeks === 1 ? "" : "s"}{" "}
                    at {result.hours_per_week}h/week
                  </p>
                </div>
              </div>

              {role && result.role === role.slug && (
                <SkillBars role={role} levels={resultLevels} />
              )}

              <h3>Study roadmap (prerequisites first)</h3>
              <RoadmapTimeline roadmap={result.roadmap} />

              {result.weekly_plan.length > 0 && (
                <>
                  <h3>Week-by-week plan</h3>
                  <WeeklyPlanView plan={result.weekly_plan} />
                </>
              )}
            </>
          )}
        </section>

        <section className="card card-wide" aria-labelledby="history-heading">
          <h2 id="history-heading">3 · Assessment history</h2>
          <HistoryList
            history={history}
            activeId={result?.assessment_id ?? null}
            onSelect={onSelectHistory}
            onDelete={onDeleteHistory}
          />
        </section>
      </main>

      <footer className="footer">
        <p>
          Scoring is deterministic and explainable — weighted gap analysis
          over a prerequisite graph, not a black-box model. Assessments are
          saved locally so progress is measurable.
        </p>
      </footer>
    </div>
  );
}
