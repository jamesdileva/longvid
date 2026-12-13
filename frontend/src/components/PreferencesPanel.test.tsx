import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import PreferencesPanel from './PreferencesPanel';
import * as feedbackService from '../services/feedback';
import type { PreferenceProfile } from '../types/feedback';

function preferences(overrides: Partial<PreferenceProfile> = {}): PreferenceProfile {
  return {
    accepted: 3,
    rejected: 1,
    edited: 1,
    exported: 2,
    total: 7,
    enough_data: true,
    confidence: 0.35,
    median_duration_seconds: 40,
    duration_range_seconds: [35, 45],
    preferred_categories: [{ category: 'reaction', count: 2, share: 0.6667 }],
    preferred_profiles: [{ profile: 'shorts', count: 2, share: 0.6667 }],
    accepted_audio_score: 0.8,
    rejected_audio_score: 0.3,
    captions_share: 1,
    zoom_share: 0.5,
    ...overrides,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('PreferencesPanel', () => {
  it('renders the learned patterns', async () => {
    vi.spyOn(feedbackService, 'getProjectPreferences').mockResolvedValue(preferences());

    render(<PreferencesPanel projectId="p-1" />);

    await waitFor(() => {
      expect(screen.getByTestId('preferences-panel')).toBeInTheDocument();
    });
    expect(screen.getByText(/40s \(usually 35s/)).toBeInTheDocument();
    expect(screen.getByText(/reaction \(67%\)/)).toBeInTheDocument();
    expect(screen.getByText(/shorts \(67%\)/)).toBeInTheDocument();
    expect(screen.getByText(/80% accepted vs 30% rejected/)).toBeInTheDocument();
    expect(screen.getByText(/captions on 100% of exports, zoom on 50% of exports/)).toBeInTheDocument();
    expect(screen.getByText('35%')).toBeInTheDocument();
  });

  it('shows a learning state with too little data', async () => {
    vi.spyOn(feedbackService, 'getProjectPreferences').mockResolvedValue(
      preferences({ enough_data: false, total: 1, median_duration_seconds: null }),
    );

    render(<PreferencesPanel projectId="p-1" />);

    const note = await screen.findByTestId('preferences-learning');
    expect(note).toHaveTextContent('1 decision recorded so far');
    expect(screen.queryByTestId('preferences-panel')).not.toBeInTheDocument();
  });

  it('shows backend errors', async () => {
    vi.spyOn(feedbackService, 'getProjectPreferences').mockRejectedValue(
      new Error('Project not found'),
    );

    render(<PreferencesPanel projectId="p-1" />);

    expect(await screen.findByRole('alert')).toHaveTextContent('Project not found');
  });
});
