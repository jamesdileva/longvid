import { Fragment, useCallback, useEffect, useState } from 'react';
import { cleanupProject, getProjectStorage } from '../services/projects';
import type { ProjectStorage } from '../types/project';
import { formatFileSize, pluralize } from '../utils/format';

interface StoragePanelProps {
  projectId: string;
}

const CATEGORY_LABELS: Record<string, string> = {
  source: 'Source videos',
  media: 'Media & thumbnails',
  analysis: 'Analysis',
  clips: 'Clips',
  exports: 'Exports',
  other: 'Other',
};

/** Workspace disk usage with orphan cleanup (roadmap 19). */
export default function StoragePanel({ projectId }: StoragePanelProps) {
  const [storage, setStorage] = useState<ProjectStorage | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setStorage(await getProjectStorage(projectId));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load storage usage');
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    setLoading(true);
    void load();
  }, [load]);

  async function handleCleanup() {
    if (busy) return;
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const result = await cleanupProject(projectId);
      setNote(
        result.removed_files > 0
          ? `Removed ${pluralize(result.removed_files, 'file')} (${formatFileSize(result.removed_bytes)}).`
          : 'Nothing to clean up.',
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to clean up workspace');
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <p className="empty-note">Loading storage…</p>;
  if (error || !storage) {
    return (
      <p className="error-note" role="alert">
        {error ?? 'Failed to load storage usage'}
      </p>
    );
  }

  const rows = Object.entries(storage.categories)
    .filter(([, bytes]) => bytes > 0)
    .sort((a, b) => b[1] - a[1]);

  return (
    <div className="storage-panel" data-testid="storage-panel">
      <dl className="detail-grid">
        <dt>Storage used</dt>
        <dd data-testid="storage-total">{formatFileSize(storage.total_bytes)}</dd>
        {rows.map(([category, bytes]) => (
          <Fragment key={category}>
            <dt>{CATEGORY_LABELS[category] ?? category}</dt>
            <dd>{formatFileSize(bytes)}</dd>
          </Fragment>
        ))}
      </dl>
      <div className="card-actions">
        <button type="button" onClick={() => void handleCleanup()} disabled={busy}>
          {busy ? 'Cleaning…' : 'Clean up unused files'}
        </button>
      </div>
      {note && <p className="empty-note">{note}</p>}
    </div>
  );
}
