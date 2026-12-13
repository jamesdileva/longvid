import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import ManualOverridePanel from './ManualOverridePanel';
import type { Clip, EditingPlan } from '../types/clip';

function clip(overrides: Partial<Clip> = {}): Clip {
  const plan: EditingPlan = {
    plan_version: 1,
    profile: 'shorts',
    source: 'source/stream.mp4',
    start: 10,
    end: 40,
    aspect_ratio: '9:16',
    captions: true,
    zoom: false,
    audio_normalization: false,
    pacing: {
      style: 'standard',
      speech_ratio: 0.8,
      silence_ratio: 0.2,
      scene_changes_per_minute: 2,
      dead_air_runs: [],
      silence_removed_seconds: 1,
      applied: true,
      video_filter: null,
      audio_filter: null,
    },
  };
  return {
    id: 1,
    video_id: 7,
    candidate_id: 3,
    title: 'Best play',
    start_seconds: 10,
    end_seconds: 40,
    duration_seconds: 30,
    editing_profile: 'shorts',
    editing_plan: plan,
    status: 'ready',
    file_size_bytes: null,
    error: null,
    file_url: '/api/clips/1/file',
    caption_srt_url: '/api/clips/1/captions/srt',
    caption_ass_url: null,
    created_at: '2026-10-14T10:05:00',
    updated_at: '2026-10-14T10:05:00',
    ...overrides,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('ManualOverridePanel', () => {
  it('seeds controls from the clip plan and disables Apply when clean', () => {
    render(<ManualOverridePanel clip={clip()} onSave={vi.fn()} />);

    expect(screen.getByLabelText('Crop aspect ratio')).toHaveValue('9:16');
    expect(screen.getByLabelText('Captions')).toBeChecked();
    expect(screen.getByLabelText('Zoom effects')).not.toBeChecked();
    expect(screen.getByLabelText(/Pacing/)).toBeChecked();
    expect(screen.getByLabelText('Audio normalization')).not.toBeChecked();
    expect(screen.getByRole('button', { name: 'Apply overrides' })).toBeDisabled();
  });

  it('sends the full override set when toggled', async () => {
    const onSave = vi.fn().mockResolvedValue(undefined);

    render(<ManualOverridePanel clip={clip()} onSave={onSave} />);

    fireEvent.click(screen.getByLabelText('Captions'));
    fireEvent.click(screen.getByLabelText('Zoom effects'));
    fireEvent.change(screen.getByLabelText('Crop aspect ratio'), { target: { value: '1:1' } });
    fireEvent.click(screen.getByRole('button', { name: 'Apply overrides' }));

    await waitFor(() => {
      expect(onSave).toHaveBeenCalledWith(1, {
        captions: false,
        zoom: true,
        pacing: true,
        audioNormalization: false,
        aspectRatio: '1:1',
      });
    });
  });

  it('surfaces save errors', async () => {
    const onSave = vi.fn().mockRejectedValue(new Error('backend said no'));

    render(<ManualOverridePanel clip={clip()} onSave={onSave} />);

    fireEvent.click(screen.getByLabelText('Captions'));
    fireEvent.click(screen.getByRole('button', { name: 'Apply overrides' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('backend said no');
  });
});
