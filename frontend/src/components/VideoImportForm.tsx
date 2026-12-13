import { useState } from 'react';

interface VideoImportFormProps {
  /** Runs the import for the returned path; resolves when finished. */
  onImport: (path: string) => Promise<void> | void;
}

export default function VideoImportForm({ onImport }: VideoImportFormProps) {
  const [path, setPath] = useState('');
  const [busy, setBusy] = useState(false);
  const [dragNote, setDragNote] = useState<string | null>(null);

  async function submit(candidate: string) {
    const trimmed = candidate.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    try {
      await onImport(trimmed);
      setPath('');
    } finally {
      setBusy(false);
    }
  }

  async function browse() {
    if (busy) return;
    const bridge = window.longvid;
    if (!bridge) return; // native dialog unavailable in plain browser dev
    const chosen = await bridge.chooseVideo();
    if (chosen) await submit(chosen);
  }

  async function handleDrop(event: React.DragEvent) {
    event.preventDefault();
    setDragNote(null);
    const file = event.dataTransfer.files?.[0];
    if (!file) return;
    const bridge = window.longvid;
    const droppedPath = bridge?.filePathForFile?.(file);
    if (!droppedPath) {
      // Plain-browser dev has no filesystem path for dropped files.
      setDragNote('Drag-and-drop works in the desktop app — here, type or browse for a path.');
      return;
    }
    await submit(droppedPath);
  }

  return (
    <form
      className="video-import"
      onSubmit={(event) => {
        event.preventDefault();
        void submit(path);
      }}
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => void handleDrop(event)}
    >
      <input
        aria-label="Video file path"
        placeholder="Video file path (or use Browse…)"
        value={path}
        onChange={(event) => setPath(event.target.value)}
      />
      <button type="button" onClick={() => void browse()} disabled={busy || !window.longvid}>
        Browse…
      </button>
      <button type="submit" disabled={busy || !path.trim()}>
        {busy ? 'Importing…' : 'Import video'}
      </button>
      {dragNote && <p className="empty-note">{dragNote}</p>}
    </form>
  );
}
