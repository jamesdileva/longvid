import type { Video } from '../types/video';
import type { WatchedFolder } from '../types/watchedFolder';
import { apiRequest } from './http';

/** List the folders a project polls for new videos. */
export async function listWatchedFolders(projectId: string): Promise<WatchedFolder[]> {
  return apiRequest<WatchedFolder[]>(`/projects/${projectId}/watched-folders`);
}

/** Register an existing absolute directory for automatic video imports. */
export async function addWatchedFolder(projectId: string, path: string): Promise<WatchedFolder> {
  return apiRequest<WatchedFolder>(`/projects/${projectId}/watched-folders`, {
    method: 'POST',
    body: JSON.stringify({ path }),
  });
}

/** Pause or resume polling for a folder without deleting its history. */
export async function updateWatchedFolder(
  folderId: number,
  enabled: boolean,
): Promise<WatchedFolder> {
  return apiRequest<WatchedFolder>(`/watched-folders/${folderId}`, {
    method: 'PATCH',
    body: JSON.stringify({ enabled }),
  });
}

/** Stop watching a folder; already imported videos are kept. */
export async function deleteWatchedFolder(folderId: number): Promise<void> {
  return apiRequest<void>(`/watched-folders/${folderId}`, { method: 'DELETE' });
}

/** Scan immediately instead of waiting for the background poll. */
export async function scanWatchedFolder(folderId: number): Promise<Video[]> {
  return apiRequest<Video[]>(`/watched-folders/${folderId}/scan`, { method: 'POST' });
}
