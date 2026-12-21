/** Shared API types — mirror the FastAPI response models in backend/app/main.py. */

export interface Skill {
  name: string;
  required_level: number;
  importance: number;
  hours_per_level: number;
  prerequisites: string[];
}

export interface Role {
  slug: string;
  title: string;
  description: string;
  skills: Skill[];
}

export interface RoadmapItem {
  position: number;
  skill: string;
  current_level: number;
  required_level: number;
  gap: number;
  priority_score: number;
  estimated_hours: number;
  suggested_weeks: number;
  prerequisites: string[];
}

export interface WeekAllocation {
  skill: string;
  hours: number;
}

export interface WeekPlan {
  week: number;
  allocations: WeekAllocation[];
  total_hours: number;
}

export interface Progress {
  previous_assessment_id: number;
  previous_readiness_percent: number;
  delta_percent: number;
}

export interface AnalyzeResponse {
  assessment_id: number | null;
  role: string;
  role_title: string;
  readiness_percent: number;
  hours_per_week: number;
  roadmap: RoadmapItem[];
  weekly_plan: WeekPlan[];
  total_estimated_hours: number;
  total_weeks: number;
  progress: Progress | null;
  created_at: string | null;
}

export interface AssessmentSummary {
  id: number;
  role: string;
  role_title: string;
  readiness_percent: number;
  hours_per_week: number;
  total_estimated_hours: number;
  created_at: string;
  progress: Progress | null;
}

export interface AssessmentDetail extends AssessmentSummary {
  current_levels: Record<string, number>;
  roadmap: RoadmapItem[];
  weekly_plan: WeekPlan[];
  total_weeks: number;
}
