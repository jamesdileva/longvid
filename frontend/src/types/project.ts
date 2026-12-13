/** Project contract types (mirror of backend Pydantic schemas). */

export type ProjectStatus = 'active' | 'archived';

export interface Project {
  id: string;
  name: string;
  description: string | null;
  status: ProjectStatus;
  workspace_path: string;
  /** Automatic top clips (roadmap 14.2). */
  auto_clips_enabled: boolean;
  auto_clip_count: number;
  auto_clip_max_duration_seconds: number | null;
  auto_clip_profile: string;
  video_count: number;
  clip_count: number;
  created_at: string;
  updated_at: string;
}

export interface ProjectCreate {
  name: string;
  description?: string | null;
}

export interface ProjectUpdate {
  name?: string;
  description?: string | null;
  status?: ProjectStatus;
  auto_clips_enabled?: boolean;
  auto_clip_count?: number;
  /** Null clears the project-level duration cap. */
  auto_clip_max_duration_seconds?: number | null;
  auto_clip_profile?: string;
}

/** Workspace disk usage by category (roadmap 19). */
export interface ProjectStorage {
  project_id: string;
  total_bytes: number;
  categories: Record<string, number>;
}

/** Outcome of POST /projects/{id}/cleanup. */
export interface CleanupResult {
  removed_files: number;
  removed_bytes: number;
}

/** Response of POST /projects/{id}/auto-clips/apply. */
export interface AutoClipsApplyResult {
  clip_count: number;
  status: string;
}
