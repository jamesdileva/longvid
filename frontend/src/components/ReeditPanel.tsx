import { useState } from 'react';

interface ReeditPanelProps {
  clipId: number;
  /** Send the request; resolves with the applied-change labels. */
  onReedit: (clipId: number, request: string) => Promise<string[]>;
  disabled?: boolean;
}

/**
 * AI re-edit request box (roadmap 17.3): describe the change in plain
 * words ("make it faster", "more TikTok-style") and the clip's plan is
 * regenerated. Applied labels come back from the backend for confirmation.
 */
export default function ReeditPanel({ clipId, onReedit, disabled = false }: ReeditPanelProps) {
  const [request, setRequest] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  async function handleApply() {
    const trimmed = request.trim();
    if (busy || disabled || !trimmed) return;
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const applied = await onReedit(clipId, trimmed);
      setNote(
        applied.length > 0
          ? `Applied: ${applied.join(', ')}`
          : 'No changes were needed for that request.',
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to apply re-edit');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="reedit-panel" data-testid="reedit-panel">
      <form
        className="reedit-form"
        onSubmit={(event) => {
          event.preventDefault();
          void handleApply();
        }}
      >
        <input
          aria-label="Re-edit request"
          placeholder='e.g. "make it faster and add captions"'
          value={request}
          disabled={disabled}
          onChange={(event) => setRequest(event.target.value)}
        />
        <button type="submit" disabled={disabled || busy || !request.trim()}>
          {busy ? 'Applying…' : 'Apply re-edit'}
        </button>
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
