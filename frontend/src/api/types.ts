/** Shapes returned by the API (backend/app/api/schemas.py). */

export type Role = "student" | "teacher" | "guardian" | "school_admin" | "platform_admin";

export interface Identity { id: string; role: Role }

export interface StudentSummary { id: string; display_name: string; school_id: string; class_id: string }

export interface ResultItem {
  id: string; assessment_id: string; attempt_no: number; official_score: number;
  submitted_at: string; version: number;
}

export interface Report {
  id: string; student_id: string; academic_year: string; mean_score: number; summary: string;
  version: number; computed_at: string; is_stale: boolean; stale_since: string | null;
}

export type ConsentState = "pending" | "granted" | "withdrawn";
export interface ConsentStates { tutoring: ConsentState; assessment_processing: ConsentState; learning_analytics: ConsentState }
export interface ConsentResponse { student_id: string; effective: ConsentStates; by_guardian?: (ConsentStates & { guardian_id: string })[] }

export interface ChildSummary { student: StudentSummary; reports: Report[]; results: ResultItem[]; consent: ConsentStates }

export interface AssessmentSummary { id: string; title: string; subject_id: string; class_id: string; max_score: number; published_at: string }
export interface AssessmentItem { id: string; position: number; prompt: string; points: number }
export interface AssessmentDetail extends AssessmentSummary { items: AssessmentItem[] }

export interface SubmitResponse { outcome: "created" | "already_stored"; submission: ResultItem }

export interface Lesson { id: string; class_id: string; author_id: string; title: string; body: string; created_at: string }

export interface Incident {
  id: number;
  opened_at: string;
  subject_user_id: string;
  school_id: string | null;
  rules: string[];
  severity: "low" | "medium" | "high";
  status: "open" | "contained" | "closed";
  summary: string;
  evidence: Record<string, unknown>;
  actions: string[];
  closed_by: string | null;
  resolution: string | null;
}

export interface IncidentDetail {
  incident: Incident;
  timeline: { at: string; kind: string; description: string }[];
}
