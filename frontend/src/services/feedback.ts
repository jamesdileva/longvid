import type {
  FeedbackEvent,
  FeedbackKind,
  FeedbackSummary,
  PreferenceProfile,
} from '../types/feedback';
import { apiRequest } from './http';

/** Recent feedback events for a project, newest first. */
export async function listProjectFeedback(
  projectId: string,
  options: { kind?: FeedbackKind; limit?: number } = {},
): Promise<FeedbackEvent[]> {
  const params = new URLSearchParams();
  if (options.kind) params.set('kind', options.kind);
  if (options.limit !== undefined) params.set('limit', String(options.limit));
  const query = params.toString();
  return apiRequest<FeedbackEvent[]>(
    `/projects/${projectId}/feedback${query ? `?${query}` : ''}`,
  );
}

/** Learned preference profile distilled from the project's feedback. */
export async function getProjectPreferences(projectId: string): Promise<PreferenceProfile> {
  return apiRequest<PreferenceProfile>(`/projects/${projectId}/preferences`);
}

/** Per-kind counts of every recorded decision in a project. */
export async function getProjectFeedbackSummary(projectId: string): Promise<FeedbackSummary> {
  return apiRequest<FeedbackSummary>(`/projects/${projectId}/feedback/summary`);
}
