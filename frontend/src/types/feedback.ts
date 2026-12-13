/** Feedback contract types (mirror of backend Pydantic schemas). */

export type FeedbackKind = 'accepted' | 'rejected' | 'edited' | 'exported';

export interface FeedbackEvent {
  id: number;
  kind: FeedbackKind;
  project_id: string;
  video_id: number | null;
  candidate_id: number | null;
  clip_id: number | null;
  export_id: number | null;
  video_filename: string | null;
  created_at: string;
}

export interface FeedbackSummary {
  accepted: number;
  rejected: number;
  edited: number;
  exported: number;
  total: number;
}
