import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import ClipTimeline from './ClipTimeline';
import type { Clip } from '../types/clip';

function clip(overrides: Partial<Clip> = {}): Clip {
  return {
    id: 1,
    video_id: 7,
    candidate_id: 3,
    title: 'Best play',
    start_seconds: 10,
    end_seconds: 40,
    duration_seconds: 30,
    editing_profile: 'clean',
    editing_plan: null,
    status: 'ready',
    file_size_bytes: null,
    error: null,
    file_url: '/api/clips/1/file',
    caption_srt_url: null,
    caption_ass_url: null,
    created_at: '2026-10-14T10:05:00',
    updated_at: '2026-10-14T10:05:00',
    ...overrides,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('ClipTimeline', () => {
  it('renders the saved range over the source duration', () => {
    render(<ClipTimeline clip={clip()} durationSeconds={100} onSave={vi.fn()} />);

    const region = screen.getByTestId('timeline-region');
    expect(region.style.left).toBe('10%');
    expect(region.style.width).toBe('30%');
    expect(screen.getByTestId('timeline-range')).toHaveTextContent('0:10 – 0:40');
    expect(screen.getByRole('button', { name: 'Save range' })).toBeDisabled();
  });

  it('edits the end via the range input and saves', async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);

    render(<ClipTimeline clip={clip()} durationSeconds={100} onSave={onSave} />);

    fireEvent.change(screen.getByLabelText('Clip end'), { target: { value: '50' } });
    expect(screen.getByTestId('timeline-range')).toHaveTextContent('0:50');
    expect(screen.getByTestId('timeline-region').style.width).toBe('40%');

    fireEvent.click(screen.getByRole('button', { name: 'Save range' }));

    await waitFor(() => {
      expect(onSave).toHaveBeenCalledWith(1, 10, 50);
    });
  });

  it('clamps the start before the end', async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);

    render(<ClipTimeline clip={clip()} durationSeconds={100} onSave={onSave} />);

    fireEvent.change(screen.getByLabelText('Clip start'), { target: { value: '45' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save range' }));

    await waitFor(() => {
      expect(onSave).toHaveBeenCalled();
    });
    const [, start] = onSave.mock.calls[0] as [number, number, number];
    expect(start).toBeLessThan(40);
  });

  it('surfaces save errors', async () => {
    const onSave = vi.fn().mockRejectedValue(new Error('Clip end must be after its start'));

    render(<ClipTimeline clip={clip()} durationSeconds={100} onSave={onSave} />);

    fireEvent.change(screen.getByLabelText('Clip end'), { target: { value: '60' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save range' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('must be after');
  });

  it('disables editing when disabled', () => {
    render(<ClipTimeline clip={clip()} durationSeconds={100} onSave={vi.fn()} disabled />);

    expect(screen.getByLabelText('Clip start')).toBeDisabled();
    expect(screen.getByLabelText('Clip end')).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Save range' })).toBeDisabled();
  });
});
