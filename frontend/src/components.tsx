/** Presentational components: readiness ring, skill bars, roadmap timeline,
 * weekly plan, and history. Pure SVG/CSS visuals — no chart library. */
import type {
  AssessmentSummary,
  Progress,
  RoadmapItem,
  Role,
  WeekPlan,
} from "./types";

export const LEVEL_LABELS = [
  "No experience",
  "Beginner",
  "Basic",
  "Intermediate",
  "Advanced",
  "Expert",
] as const;

export function ReadinessRing({ percent }: { percent: number }) {
  const radius = 52;
  const circumference = 2 * Math.PI * radius;
  const filled = (Math.min(100, Math.max(0, percent)) / 100) * circumference;
  return (
    <div className="ring-wrap">
      <svg
        className="ring"
        viewBox="0 0 128 128"
        role="img"
        aria-label={`Readiness ${percent} percent`}
      >
        <circle className="ring-track" cx="64" cy="64" r={radius} />
        <circle
          className="ring-value"
          cx="64"
          cy="64"
          r={radius}
          strokeDasharray={`${filled} ${circumference}`}
          transform="rotate(-90 64 64)"
        />
        <text className="ring-text" x="64" y="60" textAnchor="middle">
          {percent}%
        </text>
        <text className="ring-caption" x="64" y="80" textAnchor="middle">
          ready
        </text>
      </svg>
    </div>
  );
}

export function ProgressBadge({ progress }: { progress: Progress | null }) {
  if (!progress) return <span className="badge badge-muted">first assessment</span>;
  const delta = progress.delta_percent;
  const cls = delta > 0 ? "badge-up" : delta < 0 ? "badge-down" : "badge-muted";
  const arrow = delta > 0 ? "▲" : delta < 0 ? "▼" : "■";
  const sign = delta > 0 ? "+" : "";
  return (
    <span
      className={`badge ${cls}`}
      title={`Previous readiness ${progress.previous_readiness_percent}%`}
    >
      {arrow} {sign}
      {delta}% vs last time
    </span>
  );
}

export function SkillBars({
  role,
  levels,
}: {
  role: Role;
  levels: Record<string, number>;
}) {
  return (
    <div className="skill-bars">
      {role.skills.map((skill) => {
        const current = levels[skill.name] ?? 0;
        const met = current >= skill.required_level;
        return (
          <div className="skill-bar-row" key={skill.name}>
            <span className="skill-bar-name">{skill.name}</span>
            <div
              className="skill-bar-track"
              role="img"
              aria-label={`${skill.name}: level ${current} of required ${skill.required_level}`}
            >
              <div
                className={`skill-bar-fill${met ? " met" : ""}`}
                style={{ width: `${(current / 5) * 100}%` }}
              />
              <div
                className="skill-bar-target"
                style={{ left: `${(skill.required_level / 5) * 100}%` }}
                aria-hidden="true"
              />
            </div>
            <span className="skill-bar-levels">
              {current} / {skill.required_level}
              {met ? " ✓" : ""}
            </span>
          </div>
        );
      })}
      <p className="hint">Bar = your level · tick = level the role expects</p>
    </div>
  );
}

export function RoadmapTimeline({ roadmap }: { roadmap: RoadmapItem[] }) {
  if (roadmap.length === 0) {
    return (
      <p className="empty-state">
        No gaps — you meet every requirement for this role. Time to apply.
      </p>
    );
  }
  return (
    <ol className="timeline">
      {roadmap.map((item) => (
        <li className="timeline-item" key={item.skill}>
          <span className="timeline-dot" aria-hidden="true">
            {item.position}
          </span>
          <div className="timeline-body">
            <div className="timeline-head">
              <strong>{item.skill}</strong>
              <span className="timeline-meta">
                level {item.current_level} → {item.required_level} · ~
                {item.estimated_hours}h · priority {item.priority_score}
              </span>
            </div>
            {item.prerequisites.length > 0 && (
              <p className="timeline-prereqs">
                Builds on: {item.prerequisites.join(", ")}
              </p>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}

export function WeeklyPlanView({ plan }: { plan: WeekPlan[] }) {
  if (plan.length === 0) return null;
  return (
    <div className="week-grid">
      {plan.map((week) => (
        <article className="week-card" key={week.week}>
          <h4>
            Week {week.week}
            <span className="week-hours">{week.total_hours}h</span>
          </h4>
          <ul>
            {week.allocations.map((alloc, i) => (
              <li key={`${alloc.skill}-${i}`}>
                {alloc.skill} <span className="muted">· {alloc.hours}h</span>
              </li>
            ))}
          </ul>
        </article>
      ))}
    </div>
  );
}

export function HistoryList({
  history,
  activeId,
  onSelect,
  onDelete,
}: {
  history: AssessmentSummary[];
  activeId: number | null;
  onSelect: (id: number) => void;
  onDelete: (id: number) => void;
}) {
  if (history.length === 0) {
    return (
      <p className="empty-state">
        No saved assessments yet. Run an analysis and it will appear here so
        you can track progress over time.
      </p>
    );
  }
  return (
    <ul className="history-list">
      {history.map((entry) => (
        <li
          key={entry.id}
          className={`history-item${entry.id === activeId ? " active" : ""}`}
        >
          <button
            type="button"
            className="history-main"
            onClick={() => onSelect(entry.id)}
            aria-label={`View assessment ${entry.id} for ${entry.role_title}, ${entry.readiness_percent} percent ready`}
          >
            <span className="history-role">{entry.role_title}</span>
            <span className="history-meta">
              {new Date(entry.created_at).toLocaleString()} ·{" "}
              {entry.readiness_percent}% ready · {entry.total_estimated_hours}h
              of study planned
            </span>
          </button>
          <ProgressBadge progress={entry.progress} />
          <button
            type="button"
            className="icon-button"
            onClick={() => onDelete(entry.id)}
            aria-label={`Delete assessment ${entry.id}`}
            title="Delete"
          >
            ✕
          </button>
        </li>
      ))}
    </ul>
  );
}
