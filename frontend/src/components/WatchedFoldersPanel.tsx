import { useEffect, useState } from 'react';
import {
  addWatchedFolder,
  deleteWatchedFolder,
  listWatchedFolders,
  scanWatchedFolder,
  updateWatchedFolder,
} from '../services/watchedFolders';
import type { WatchedFolder } from '../types/watchedFolder';
import { formatTimestamp, pluralize } from '../utils/format';

interface WatchedFoldersPanelProps {
  projectId: string;
  /** Notifies the parent that a scan imported videos so it can refresh. */
  onVideosChanged?: () => void;
}

export default function WatchedFoldersPanel({ projectId, onVideosChanged }: WatchedFoldersPanelProps) {
  const [folders, setFolders] = useState<WatchedFolder[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [path, setPath] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    listWatchedFolders(projectId)
      .then((loaded) => {
        if (!active) return;
        setFolders(loaded);
        setError(null);
      })
      .catch((err: unknown) => {
        if (active) setError(err instanceof Error ? err.message : 'Failed to load watched folders');
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [projectId]);

  async function watchFolder(candidate: string) {
    const trimmed = candidate.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setError(null);
    try {
      const folder = await addWatchedFolder(projectId, trimmed);
      setFolders((current) => [...current, folder]);
      setPath('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to watch folder');
    } finally {
      setBusy(false);
    }
  }

  async function browse() {
    if (busy) return;
    const bridge = window.longvid;
    if (!bridge) return; // native dialog unavailable in plain browser dev
    const chosen = await bridge.chooseDirectory();
    if (chosen) await watchFolder(chosen);
  }

  async function scanNow(folder: WatchedFolder) {
    setError(null);
    try {
      const imported = await scanWatchedFolder(folder.id);
      // Refresh the row (imported count, last scan) and the parent video list.
      const fresh = await listWatchedFolders(projectId);
      setFolders(fresh);
      if (imported.length > 0) onVideosChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to scan folder');
    }
  }

  async function toggleEnabled(folder: WatchedFolder) {
    setError(null);
    try {
      const updated = await updateWatchedFolder(folder.id, !folder.enabled);
      setFolders((current) => current.map((item) => (item.id === updated.id ? updated : item)));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update watched folder');
    }
  }

  async function remove(folder: WatchedFolder) {
    setError(null);
    try {
      await deleteWatchedFolder(folder.id);
      setFolders((current) => current.filter((item) => item.id !== folder.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to remove watched folder');
    }
  }

  return (
    <>
      <form
        className="video-import"
        onSubmit={(event) => {
          event.preventDefault();
          void watchFolder(path);
        }}
      >
        <input
          aria-label="Watched folder path"
          placeholder="Folder to watch for new videos (or use Browse…)"
          value={path}
          onChange={(event) => setPath(event.target.value)}
        />
        <button type="button" onClick={() => void browse()} disabled={busy || !window.longvid}>
          Browse…
        </button>
        <button type="submit" disabled={busy || !path.trim()}>
          {busy ? 'Watching…' : 'Watch folder'}
        </button>
      </form>
      {error && (
        <p className="error-note" role="alert">
          {error}
        </p>
      )}
      {loading ? (
        <p className="empty-note">Loading watched folders…</p>
      ) : folders.length === 0 ? (
        <p className="empty-note" data-testid="watched-folders-empty">
          No folders watched yet. New videos in a watched folder are imported and processed
          automatically.
        </p>
      ) : (
        <ul className="watched-folders" data-testid="watched-folders-list">
          {folders.map((folder) => (
            <li key={folder.id} className="watched-folder">
              <div className="watched-folder-info">
                <code className="watched-folder-path">{folder.path}</code>
                <span className={`status-pill ${folder.enabled ? 'ready' : 'offline'}`}>
                  {folder.enabled ? 'watching' : 'paused'}
                </span>
                <span className="watched-folder-meta">
                  {pluralize(folder.imported_count, 'video')} imported
                  {folder.last_scan_at ? ` · last scan ${formatTimestamp(folder.last_scan_at)}` : ''}
                </span>
                {folder.last_error && <span className="error-note">{folder.last_error}</span>}
              </div>
              <div className="card-actions">
                <button type="button" onClick={() => void scanNow(folder)}>
                  Scan now
                </button>
                <button type="button" onClick={() => void toggleEnabled(folder)}>
                  {folder.enabled ? 'Pause' : 'Resume'}
                </button>
                <button type="button" onClick={() => void remove(folder)}>
                  Remove
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
