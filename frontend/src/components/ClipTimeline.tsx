import { useEffect, useRef, useState } from 'react';
import type { Clip } from '../types/clip';
import { formatDuration } from '../utils/format';

interface ClipTimelineProps {
  clip: Clip;
  /** Source video duration in seconds; falls back to the clip end. */
  durationSeconds?: number | null;
  /** Persist a new range; the backend re-renders the clip. */
  onSave: (clipId: number, startSeconds: number, endSeconds: number) => Promise<void> | void;
  disabled?: boolean;
}

const MIN_GAP_SECONDS = 0.1;

function clamp(value: number, low: number, high: number): number {
  return Math.min(Math.max(value, low), high);
}

/**
 * Lightweight timeline editor (roadmap 17.1): the clip's range over the
 * source duration, draggable handles, accessible range inputs, and Save.
 * Draft state is local until saved.
 */
export default function ClipTimeline({
  clip,
  durationSeconds,
  onSave,
  disabled = false,
}: ClipTimelineProps) {
  const [draftStart, setDraftStart] = useState(clip.start_seconds);
  const [draftEnd, setDraftEnd] = useState(clip.end_seconds);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const trackRef = useRef<HTMLDivElement | null>(null);
  const dragging = useRef<'start' | 'end' | null>(null);

  const total = Math.max(
    durationSeconds && durationSeconds > 0 ? durationSeconds : 0,
    clip.end_seconds,
    draftEnd,
  );

  // Reset the draft whenever the saved clip changes (e.g. after a save).
  useEffect(() => {
    setDraftStart(clip.start_seconds);
    setDraftEnd(clip.end_seconds);
  }, [clip.id, clip.start_seconds, clip.end_seconds]);

  const dirty = Math.abs(draftStart - clip.start_seconds) > 0.001 || Math.abs(draftEnd - clip.end_seconds) > 0.001;

  function applyStart(value: number) {
    setDraftStart(clamp(value, 0, Math.max(draftEnd - MIN_GAP_SECONDS, 0)));
  }

  function applyEnd(value: number) {
    setDraftEnd(clamp(value, Math.min(draftStart + MIN_GAP_SECONDS, total), total));
  }

  function timeFromPointer(event: React.PointerEvent): number | null {
    const track = trackRef.current;
    if (!track) return null;
    const rect = track.getBoundingClientRect();
    if (rect.width <= 0) return null;
    const ratio = clamp((event.clientX - rect.left) / rect.width, 0, 1);
    return Math.round(ratio * total * 10) / 10;
  }

  function handlePointerDown(which: 'start' | 'end') {
    return (event: React.PointerEvent) => {
      if (disabled) return;
      dragging.current = which;
      (event.target as HTMLElement).setPointerCapture?.(event.pointerId);
    };
  }

  function handlePointerMove(event: React.PointerEvent) {
    if (!dragging.current || disabled) return;
    const seconds = timeFromPointer(event);
    if (seconds === null) return;
    if (dragging.current === 'start') applyStart(seconds);
    else applyEnd(seconds);
  }

  function endDrag() {
    dragging.current = null;
  }

  async function handleSave() {
    if (saving || disabled) return;
    setSaving(true);
    setError(null);
    try {
      await onSave(clip.id, draftStart, draftEnd);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save range');
    } finally {
      setSaving(false);
    }
  }

  const startPct = total > 0 ? (draftStart / total) * 100 : 0;
  const endPct = total > 0 ? (draftEnd / total) * 100 : 0;

  return (
    <div className="clip-timeline" data-testid="clip-timeline">
      <div
        className="timeline-track"
        ref={trackRef}
        onPointerMove={handlePointerMove}
        onPointerUp={endDrag}
        onPointerLeave={endDrag}
      >
        <div
          className="timeline-region"
          data-testid="timeline-region"
          style={{ left: `${startPct}%`, width: `${Math.max(endPct - startPct, 0)}%` }}
        />
        <button
          type="button"
          className="timeline-handle timeline-handle-start"
          data-testid="timeline-handle-start"
          aria-label="Drag clip start"
          style={{ left: `${startPct}%` }}
          disabled={disabled}
          onPointerDown={handlePointerDown('start')}
        />
        <button
          type="button"
          className="timeline-handle timeline-handle-end"
          data-testid="timeline-handle-end"
          aria-label="Drag clip end"
          style={{ left: `${endPct}%` }}
          disabled={disabled}
          onPointerDown={handlePointerDown('end')}
        />
      </div>
      <div className="timeline-controls">
        <label>
          Start
          <input
            type="range"
            aria-label="Clip start"
            min={0}
            max={total}
            step={0.1}
            value={draftStart}
            disabled={disabled}
            onChange={(event) => applyStart(Number(event.target.value))}
          />
        </label>
        <label>
          End
          <input
            type="range"
            aria-label="Clip end"
            min={0}
            max={total}
            step={0.1}
            value={draftEnd}
            disabled={disabled}
            onChange={(event) => applyEnd(Number(event.target.value))}
          />
        </label>
        <span className="timeline-range" data-testid="timeline-range">
          {formatDuration(draftStart)} – {formatDuration(draftEnd)}
        </span>
        <button
          type="button"
          onClick={() => void handleSave()}
          disabled={disabled || saving || !dirty}
        >
          {saving ? 'Saving…' : 'Save range'}
        </button>
      </div>
      {error && (
        <p className="error-note" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
