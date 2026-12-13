import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import FeedbackPanel from './FeedbackPanel';
import * as feedbackService from '../services/feedback';
import type { FeedbackEvent, FeedbackSummary } from '../types/feedback';

function event(overrides: Partial<FeedbackEvent> = {}): FeedbackEvent {
  return {
    id: 1,
    kind: 'accepted',
    project_id: 'p-1',
    video_id: 7,
    candidate_id: 3,
    clip_id: null,
    export_id: null,
    video_filename: 'stream.mp4',
    created_at: '2026-12-12T10:00:00Z',
    ...overrides,
  };
}

const SUMMARY: FeedbackSummary = {
  accepted: 2,
  rejected: 1,
  edited: 1,
  exported: 1,
  total: 5,
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe('FeedbackPanel', () => {
  it('renders counts and recent events', async () => {
    vi.spyOn(feedbackService, 'getProjectFeedbackSummary').mockResolvedValue(SUMMARY);
    vi.spyOn(feedbackService, 'listProjectFeedback').mockResolvedValue([
      event(),
      event({
        id: 2,
        kind: 'exported',
        candidate_id: null,
        clip_id: 21,
        export_id: 5,
        video_filename: 'podcast.mp4',
      }),
    ]);

    render(<FeedbackPanel projectId="p-1" />);

    await waitFor(() => {
      expect(screen.getByTestId('feedback-panel')).toBeInTheDocument();
    });
    expect(screen.getByTestId('feedback-count-accepted')).toHaveTextContent('2');
    expect(screen.getByTestId('feedback-count-rejected')).toHaveTextContent('1');
    expect(screen.getByTestId('feedback-count-edited')).toHaveTextContent('1');
    expect(screen.getByTestId('feedback-count-exported')).toHaveTextContent('1');

    const rows = screen.getByTestId('feedback-events').children;
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent('candidate #3');
    expect(rows[0]).toHaveTextContent('stream.mp4');
    expect(rows[1]).toHaveTextContent('export #5');
    expect(rows[1]).toHaveTextContent('podcast.mp4');
  });

  it('shows the empty state before any feedback', async () => {
    vi.spyOn(feedbackService, 'getProjectFeedbackSummary').mockResolvedValue({
      accepted: 0,
      rejected: 0,
      edited: 0,
      exported: 0,
      total: 0,
    });
    vi.spyOn(feedbackService, 'listProjectFeedback').mockResolvedValue([]);

    render(<FeedbackPanel projectId="p-1" />);

    expect(await screen.findByTestId('feedback-empty')).toBeInTheDocument();
  });

  it('shows backend errors', async () => {
    vi.spyOn(feedbackService, 'getProjectFeedbackSummary').mockRejectedValue(
      new Error('Project not found'),
    );
    vi.spyOn(feedbackService, 'listProjectFeedback').mockResolvedValue([]);

    render(<FeedbackPanel projectId="p-1" />);

    expect(await screen.findByRole('alert')).toHaveTextContent('Project not found');
  });
});
