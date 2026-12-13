/** Clip contract types (mirror of backend Pydantic schemas). */

export type ClipStatus = 'pending' | 'generating' | 'ready' | 'failed';

export type ClipSelection = 'top5' | 'top10' | 'all' | 'accepted';

/** Automatic trim decisions recorded by the backend (roadmap 10.2). */
export interface EditingPlanTrim {
  applied: boolean;
  original_start: number;
  original_end: number;
  sentence_start: boolean;
  sentence_end: boolean;
  silence_removed_seconds: number;
}

/** Resolved audio processing recorded by the backend (roadmap 10.4). */
export interface EditingPlanAudio {
  loudness_target_lufs: number;
  true_peak_db: number;
  loudness_range: number;
  gate_threshold_db: number;
  filter: string;
}

/** Resolved center-crop/scale conversion recorded by the backend (roadmap 11). */
export interface EditingPlanFraming {
  target_width: number;
  target_height: number;
  crop_width: number;
  crop_height: number;
  crop_x: number;
  crop_y: number;
  zoom: number;
  filter: string;
  dynamic?: boolean;
  keyframes?: number[][];
}

/** Pacing decision recorded by the backend (roadmap 12.1). */
export interface EditingPlanPacing {
  style: string;
  speech_ratio: number;
  silence_ratio: number;
  scene_changes_per_minute: number;
  dead_air_runs: number[][];
  silence_removed_seconds: number;
  applied: boolean;
  video_filter: string | null;
  audio_filter: string | null;
}

/** Deterministic editing plan recorded on a clip (guide §21). */
/** Opening hook detected by the backend (roadmap 12.4). */
export interface EditingPlanHook {
  applied: boolean;
  hook_start_seconds: number;
  hook_end_seconds: number;
  hook_text: string;
  original_start_seconds: number;
  skipped_seconds: number;
  score: number;
}

/** Keyword emphasis recorded by the backend (roadmap 12.3). */
export interface EditingPlanCaptionEmphasis {
  style: string;
  word_count: number;
  words: string[];
}

/** Dynamic zoom pulses recorded by the backend (roadmap 12.2). */
export interface EditingPlanZoom {
  scale: number;
  fps: number;
  target_width: number;
  target_height: number;
  pulses: number[][];
  filter: string;
}

export interface EditingPlan {
  plan_version: number;
  profile: string;
  source: string;
  start: number;
  end: number;
  aspect_ratio: string;
  captions: boolean;
  caption_emphasis?: EditingPlanCaptionEmphasis;
  zoom: boolean;
  audio_normalization: boolean;
  trim?: EditingPlanTrim;
  audio?: EditingPlanAudio;
  framing?: EditingPlanFraming;
  pacing?: EditingPlanPacing;
  zoom_pulses?: EditingPlanZoom;
  hook?: EditingPlanHook;
}

/** Manual override choices (roadmap 17.2), mirrored by ClipUpdate. */
export interface ClipOverrides {
  captions: boolean;
  zoom: boolean;
  pacing: boolean;
  audioNormalization: boolean;
  aspectRatio: string;
}

export interface Clip {
  id: number;
  video_id: number;
  candidate_id: number | null;
  title: string | null;
  start_seconds: number;
  end_seconds: number;
  duration_seconds: number;
  editing_profile: string;
  editing_plan: EditingPlan | null;
  status: ClipStatus;
  file_size_bytes: number | null;
  error: string | null;
  file_url: string | null;
  caption_srt_url: string | null;
  caption_ass_url: string | null;
  created_at: string;
  updated_at: string;
}
