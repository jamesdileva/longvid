import { useEffect, useState } from 'react';
import { getProjectFeedbackSummary, listProjectFeedback } from '../services/feedback';
import type { FeedbackEvent, FeedbackSummary } from '../types/feedback';
import { formatTimestamp } from '../utils/format';

interface FeedbackPanelProps {
  projectId: string;
}

const KIND_LABELS: Record<FeedbackEvent['kind'], string> = {
  accepted: 'Accepted',
  rejected: 'Rejected',
  edited: 'Edited',
  exported: 'Exported',
};

const RECENT_LIMIT = 10;

function targetLabel(event: FeedbackEvent): string {
  if (event.candidate_id !== null) return `candidate #${event.candidate_id}`;
  if (event.export_id !== null) return `export #${event.export_id}`;
  if (event.clip_id !== null) return `clip #${event.clip_id}`;
  return 'project';
}

export default function FeedbackPanel({ projectId }: FeedbackPanelProps) {
  const [summary, setSummary] = useState<FeedbackSummary | null>(null);
  const [events, setEvents] = useState<FeedbackEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    Promise.all([
      getProjectFeedbackSummary(projectId),
      listProjectFeedback(projectId, { limit: RECENT_LIMIT }),
    ])
      .then(([loadedSummary, loadedEvents]) => {
        if (!active) return;
        setSummary(loadedSummary);
        setEvents(loadedEvents);
        setError(null);
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : 'Failed to load feedback');
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [projectId]);

  if (loading) return <p className="empty-note">Loading feedback…</p>;
  if (error || !summary) {
    return (
      <p className="error-note" role="alert">
        {error ?? 'Failed to load feedback'}
      </p>
    );
  }

  if (summary.total === 0) {
    return (
      <p className="empty-note" data-testid="feedback-empty">
        No feedback recorded yet. Accepting or rejecting highlights, editing a clip, or
        exporting one teaches LongVid your taste.
      </p>
    );
  }

  return (
    <div data-testid="feedback-panel">
      <ul className="feedback-summary">
        {(Object.keys(KIND_LABELS) as FeedbackEvent['kind'][]).map((kind) => (
          <li key={kind} className="feedback-count" data-testid={`feedback-count-${kind}`}>
            <span className="feedback-count-kind">{KIND_LABELS[kind]}</span>
            <strong>{summary[kind]}</strong>
          </li>
        ))}
      </ul>
      <ul className="feedback-events" data-testid="feedback-events">
        {events.map((event) => (
          <li key={event.id} className="feedback-event">
            <span className="feedback-kind">{KIND_LABELS[event.kind]}</span>
            <span>
              {targetLabel(event)}
              {event.video_filename ? ` · ${event.video_filename}` : ''}
            </span>
            <span className="feedback-time">{formatTimestamp(event.created_at)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
