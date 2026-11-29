import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  addWatchedFolder,
  deleteWatchedFolder,
  listWatchedFolders,
  scanWatchedFolder,
  updateWatchedFolder,
} from './watchedFolders';

const FOLDER = {
  id: 3,
  project_id: 'p-1',
  path: 'D:/Recordings',
  enabled: true,
  imported_count: 2,
  last_scan_at: '2026-11-29T10:00:00Z',
  last_error: null,
  created_at: '2026-11-29T09:00:00Z',
  updated_at: '2026-11-29T10:00:00Z',
};

const BASE = 'http://127.0.0.1:8790/api';

describe('watchedFolders service', () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    vi.stubGlobal('fetch', fetchMock);
    fetchMock.mockReset();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('listWatchedFolders fetches the project folders', async () => {
    fetchMock.mockResolvedValue({ ok: true, json: async () => [FOLDER] });

    const folders = await listWatchedFolders('p-1');

    expect(folders).toEqual([FOLDER]);
    expect(fetchMock).toHaveBeenCalledWith(`${BASE}/projects/p-1/watched-folders`, expect.anything());
  });

  it('addWatchedFolder posts the path', async () => {
    fetchMock.mockResolvedValue({ ok: true, json: async () => FOLDER });

    const folder = await addWatchedFolder('p-1', 'D:/Recordings');

    expect(folder).toEqual(FOLDER);
    expect(fetchMock).toHaveBeenCalledWith(
      `${BASE}/projects/p-1/watched-folders`,
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ path: 'D:/Recordings' }),
      }),
    );
  });

  it('updateWatchedFolder patches the enabled flag', async () => {
    fetchMock.mockResolvedValue({ ok: true, json: async () => ({ ...FOLDER, enabled: false }) });

    const folder = await updateWatchedFolder(3, false);

    expect(folder.enabled).toBe(false);
    expect(fetchMock).toHaveBeenCalledWith(
      `${BASE}/watched-folders/3`,
      expect.objectContaining({
        method: 'PATCH',
        body: JSON.stringify({ enabled: false }),
      }),
    );
  });

  it('deleteWatchedFolder sends DELETE and tolerates 204', async () => {
    fetchMock.mockResolvedValue({ ok: true, status: 204, json: async () => undefined });

    await expect(deleteWatchedFolder(3)).resolves.toBeUndefined();
    expect(fetchMock).toHaveBeenCalledWith(
      `${BASE}/watched-folders/3`,
      expect.objectContaining({ method: 'DELETE' }),
    );
  });

  it('scanWatchedFolder posts and returns imported videos', async () => {
    const videos = [{ id: 11, filename: 'stream.mp4' }];
    fetchMock.mockResolvedValue({ ok: true, json: async () => videos });

    const imported = await scanWatchedFolder(3);

    expect(imported).toEqual(videos);
    expect(fetchMock).toHaveBeenCalledWith(
      `${BASE}/watched-folders/3/scan`,
      expect.objectContaining({ method: 'POST' }),
    );
  });
});
