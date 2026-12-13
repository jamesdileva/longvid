import { useEffect, useState } from 'react';
import { listEditingProfiles } from '../services/editingProfiles';
import { applyAutoClips, updateProject } from '../services/projects';
import type { EditingProfile } from '../types/editingProfile';
import type { Project } from '../types/project';
import { pluralize } from '../utils/format';

interface AutoClipsPanelProps {
  project: Project;
  /** Notifies the parent of the saved project so it can re-render counts. */
  onProjectChange?: (project: Project) => void;
  /** Notifies the parent that clips were queued so lists can refresh. */
  onClipsApplied?: () => void;
}

export default function AutoClipsPanel({
  project,
  onProjectChange,
  onClipsApplied,
}: AutoClipsPanelProps) {
  const [profiles, setProfiles] = useState<EditingProfile[]>([]);
  const [enabled, setEnabled] = useState(project.auto_clips_enabled);
  const [count, setCount] = useState(String(project.auto_clip_count));
  const [maxDuration, setMaxDuration] = useState(
    project.auto_clip_max_duration_seconds === null
      ? ''
      : String(project.auto_clip_max_duration_seconds),
  );
  const [profileKey, setProfileKey] = useState(project.auto_clip_profile);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  // Re-sync when the parent loads a different project.
  useEffect(() => {
    setEnabled(project.auto_clips_enabled);
    setCount(String(project.auto_clip_count));
    setMaxDuration(
      project.auto_clip_max_duration_seconds === null
        ? ''
        : String(project.auto_clip_max_duration_seconds),
    );
    setProfileKey(project.auto_clip_profile);
  }, [project.id, project.auto_clips_enabled, project.auto_clip_count, project.auto_clip_max_duration_seconds, project.auto_clip_profile]);

  useEffect(() => {
    let active = true;
    listEditingProfiles()
      .then((loaded) => {
        if (active) setProfiles(loaded);
      })
      .catch(() => {
        // The select still offers the project's saved profile value below.
      });
    return () => {
      active = false;
    };
  }, []);

  async function saveSettings() {
    if (busy) return;
    const parsedCount = Number.parseInt(count, 10);
    const trimmedDuration = maxDuration.trim();
    const parsedDuration = trimmedDuration === '' ? null : Number(trimmedDuration);
    if (!Number.isInteger(parsedCount) || parsedCount < 1) {
      setError('Clip count must be a whole number of at least 1.');
      return;
    }
    if (parsedDuration !== null && (!Number.isFinite(parsedDuration) || parsedDuration <= 0)) {
      setError('Max duration must be a positive number of seconds, or blank for no cap.');
      return;
    }
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const updated = await updateProject(project.id, {
        auto_clips_enabled: enabled,
        auto_clip_count: parsedCount,
        auto_clip_max_duration_seconds: parsedDuration,
        auto_clip_profile: profileKey,
      });
      onProjectChange?.(updated);
      setNote('Auto-clip settings saved.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save auto-clip settings');
    } finally {
      setBusy(false);
    }
  }

  async function applyNow() {
    if (busy) return;
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const result = await applyAutoClips(project.id);
      setNote(
        result.clip_count > 0
          ? `Queued rendering for ${pluralize(result.clip_count, 'clip')}.`
          : 'No new clips to create — matching candidates are already clipped.',
      );
      onClipsApplied?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to apply auto clips');
    } finally {
      setBusy(false);
    }
  }

  const profileOptions =
    profiles.length > 0
      ? profiles
      : [
          {
            key: profileKey,
            label: profileKey,
            description: '',
            aspect_ratio: '',
            captions: false,
            zoom: false,
            audio_normalization: false,
            max_duration_seconds: null,
            pacing: 'relaxed',
            hook: false,
          },
        ];

  return (
    <div data-testid="auto-clips-panel">
      <p className="empty-note">
        <span className={`status-pill ${enabled ? 'ready' : 'offline'}`}>
          {enabled ? 'on' : 'off'}
        </span>{' '}
        {enabled
          ? `After highlights are detected, the top ${project.auto_clip_count} qualifying clips are rendered automatically.`
          : 'Disabled — clips are only created when you ask.'}
      </p>
      <form
        noValidate
        className="auto-clips-form"
        onSubmit={(event) => {
          event.preventDefault();
          void saveSettings();
        }}
      >
        <label className="auto-clips-toggle">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(event) => setEnabled(event.target.checked)}
          />
          Create top clips automatically
        </label>
        <label>
          Clip count
          <input
            aria-label="Auto-clip count"
            type="number"
            min={1}
            max={50}
            value={count}
            onChange={(event) => setCount(event.target.value)}
          />
        </label>
        <label>
          Max clip duration (seconds, blank = no cap)
          <input
            aria-label="Auto-clip max duration seconds"
            type="number"
            min={0}
            value={maxDuration}
            onChange={(event) => setMaxDuration(event.target.value)}
          />
        </label>
        <label>
          Editing profile
          <select
            aria-label="Auto-clip profile"
            value={profileKey}
            onChange={(event) => setProfileKey(event.target.value)}
          >
            {profileOptions.map((profile) => (
              <option key={profile.key} value={profile.key}>
                {profile.label}
                {profile.aspect_ratio ? ` (${profile.aspect_ratio})` : ''}
              </option>
            ))}
          </select>
        </label>
        <div className="card-actions">
          <button type="submit" disabled={busy}>
            {busy ? 'Saving…' : 'Save auto-clip settings'}
          </button>
          <button
            type="button"
            onClick={() => void applyNow()}
            disabled={busy || !project.auto_clips_enabled}
            title={
              project.auto_clips_enabled
                ? 'Create clips now from existing candidates'
                : 'Save settings with auto clips enabled first'
            }
          >
            Apply to existing videos
          </button>
        </div>
      </form>
      {note && <p className="empty-note">{note}</p>}
      {error && (
        <p className="error-note" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
