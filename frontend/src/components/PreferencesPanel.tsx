import { useEffect, useState } from 'react';
import { getProjectPreferences } from '../services/feedback';
import type { PreferenceProfile } from '../types/feedback';

interface PreferencesPanelProps {
  projectId: string;
}

function formatSeconds(value: number): string {
  return `${Math.round(value)}s`;
}

function formatShare(share: number): string {
  return `${Math.round(share * 100)}%`;
}

function formatScore(score: number): string {
  return `${Math.round(score * 100)}%`;
}

export default function PreferencesPanel({ projectId }: PreferencesPanelProps) {
  const [preferences, setPreferences] = useState<PreferenceProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    getProjectPreferences(projectId)
      .then((loaded) => {
        if (!active) return;
        setPreferences(loaded);
        setError(null);
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : 'Failed to load preferences');
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [projectId]);

  if (loading) return <p className="empty-note">Learning your taste…</p>;
  if (error || !preferences) {
    return (
      <p className="error-note" role="alert">
        {error ?? 'Failed to load preferences'}
      </p>
    );
  }

  if (!preferences.enough_data) {
    return (
      <p className="empty-note" data-testid="preferences-learning">
        LongVid is still learning your taste — {preferences.total}{' '}
        {preferences.total === 1 ? 'decision' : 'decisions'} recorded so far. Patterns
        appear once at least 3 highlights have been accepted or exported.
      </p>
    );
  }

  const [rangeLo, rangeHi] = preferences.duration_range_seconds ?? [];
  const rows: Array<[string, string]> = [];
  if (preferences.median_duration_seconds !== null) {
    rows.push([
      'Typical clip length',
      rangeLo !== undefined && rangeHi !== undefined
        ? `${formatSeconds(preferences.median_duration_seconds)} (usually ${formatSeconds(rangeLo)}–${formatSeconds(rangeHi)})`
        : formatSeconds(preferences.median_duration_seconds),
    ]);
  }
  if (preferences.preferred_categories.length > 0) {
    rows.push([
      'Favorite moments',
      preferences.preferred_categories
        .map((entry) => `${entry.category} (${formatShare(entry.share)})`)
        .join(', '),
    ]);
  }
  if (preferences.preferred_profiles.length > 0) {
    rows.push([
      'Go-to style',
      preferences.preferred_profiles
        .map((entry) => `${entry.profile} (${formatShare(entry.share)})`)
        .join(', '),
    ]);
  }
  if (preferences.accepted_audio_score !== null) {
    rows.push([
      'Audio energy',
      preferences.rejected_audio_score !== null
        ? `${formatScore(preferences.accepted_audio_score)} accepted vs ${formatScore(preferences.rejected_audio_score)} rejected`
        : `${formatScore(preferences.accepted_audio_score)} on accepted highlights`,
    ]);
  }
  if (preferences.captions_share !== null || preferences.zoom_share !== null) {
    const parts: string[] = [];
    if (preferences.captions_share !== null) {
      parts.push(`captions on ${formatShare(preferences.captions_share)} of exports`);
    }
    if (preferences.zoom_share !== null) {
      parts.push(`zoom on ${formatShare(preferences.zoom_share)} of exports`);
    }
    rows.push(['Effects', parts.join(', ')]);
  }

  return (
    <div data-testid="preferences-panel">
      <dl className="preferences-list">
        {rows.map(([label, value]) => (
          <div key={label} className="preference-row">
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
        <div className="preference-row">
          <dt>Confidence</dt>
          <dd>{formatScore(preferences.confidence)}</dd>
        </div>
      </dl>
    </div>
  );
}
