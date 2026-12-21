/** Typed API client. The backend returns one error envelope for every
 * failure — { error: { code, message, details } } — parsed here so the UI
 * only ever deals with a readable Error message. */
import type {
  AnalyzeResponse,
  AssessmentDetail,
  AssessmentSummary,
  Role,
} from "./types";

const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";

interface ErrorEnvelope {
  error?: { code?: string; message?: string };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...init,
    });
  } catch {
    throw new Error(
      `Can't reach the LearnLoop API at ${API_BASE}. Is the backend running? ` +
        "(cd backend && uvicorn app.main:app --port 8000)",
    );
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as ErrorEnvelope;
      if (body.error?.message) message = body.error.message;
    } catch {
      /* non-JSON error body — keep the status message */
    }
    throw new Error(message);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export function fetchRoles(): Promise<Role[]> {
  return request<Role[]>("/roles");
}

export function analyzeSkillGap(
  role: string,
  currentLevels: Record<string, number>,
  hoursPerWeek: number,
): Promise<AnalyzeResponse> {
  return request<AnalyzeResponse>("/analyze", {
    method: "POST",
    body: JSON.stringify({
      role,
      current_levels: currentLevels,
      hours_per_week: hoursPerWeek,
      save: true,
    }),
  });
}

export function fetchHistory(role?: string): Promise<AssessmentSummary[]> {
  const query = role ? `?role=${encodeURIComponent(role)}` : "";
  return request<AssessmentSummary[]>(`/assessments${query}`);
}

export function fetchAssessment(id: number): Promise<AssessmentDetail> {
  return request<AssessmentDetail>(`/assessments/${id}`);
}

export function deleteAssessment(id: number): Promise<void> {
  return request<void>(`/assessments/${id}`, { method: "DELETE" });
}
