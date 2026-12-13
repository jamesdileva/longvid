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

export interface CategoryPreference {
  category: string;
  count: number;
  share: number;
}

export interface ProfilePreference {
  profile: string;
  count: number;
  share: number;
}

/** Learned per-project preferences (roadmap 15.2). */
export interface PreferenceProfile {
  accepted: number;
  rejected: number;
  edited: number;
  exported: number;
  total: number;
  enough_data: boolean;
  confidence: number;
  median_duration_seconds: number | null;
  duration_range_seconds: number[] | null;
  preferred_categories: CategoryPreference[];
  preferred_profiles: ProfilePreference[];
  accepted_audio_score: number | null;
  rejected_audio_score: number | null;
  captions_share: number | null;
  zoom_share: number | null;
}

export interface FeedbackSummary {
  accepted: number;
  rejected: number;
  edited: number;
  exported: number;
  total: number;
}
