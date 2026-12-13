import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import ReeditPanel from './ReeditPanel';

afterEach(() => {
  vi.restoreAllMocks();
});

describe('ReeditPanel', () => {
  it('sends the typed request and confirms applied changes', async () => {
    const onReedit = vi.fn().mockResolvedValue(['faster pacing', 'captions on']);

    render(<ReeditPanel clipId={1} onReedit={onReedit} />);

    fireEvent.change(screen.getByLabelText('Re-edit request'), {
      target: { value: '  make it faster and add captions  ' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Apply re-edit' }));

    await waitFor(() => {
      expect(onReedit).toHaveBeenCalledWith(1, 'make it faster and add captions');
    });
    expect(await screen.findByText('Applied: faster pacing, captions on')).toBeInTheDocument();
  });

  it('reports when no changes were needed', async () => {
    const onReedit = vi.fn().mockResolvedValue([]);

    render(<ReeditPanel clipId={1} onReedit={onReedit} />);

    fireEvent.change(screen.getByLabelText('Re-edit request'), { target: { value: 'more tiktok' } });
    fireEvent.click(screen.getByRole('button', { name: 'Apply re-edit' }));

    expect(await screen.findByText('No changes were needed for that request.')).toBeInTheDocument();
  });

  it('surfaces backend errors', async () => {
    const onReedit = vi.fn().mockRejectedValue(new Error("Couldn't understand that re-edit."));

    render(<ReeditPanel clipId={1} onReedit={onReedit} />);

    fireEvent.change(screen.getByLabelText('Re-edit request'), { target: { value: 'blah' } });
    fireEvent.click(screen.getByRole('button', { name: 'Apply re-edit' }));

    expect(await screen.findByRole('alert')).toHaveTextContent("Couldn't understand");
  });

  it('disables apply for an empty request', () => {
    render(<ReeditPanel clipId={1} onReedit={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'Apply re-edit' })).toBeDisabled();
  });
});
