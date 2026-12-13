import type { FeedbackEvent, FeedbackKind, FeedbackSummary } from '../types/feedback';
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

/** Per-kind counts of every recorded decision in a project. */
export async function getProjectFeedbackSummary(projectId: string): Promise<FeedbackSummary> {
  return apiRequest<FeedbackSummary>(`/projects/${projectId}/feedback/summary`);
}
