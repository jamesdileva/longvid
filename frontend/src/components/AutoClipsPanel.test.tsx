import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import AutoClipsPanel from './AutoClipsPanel';
import * as editingProfilesService from '../services/editingProfiles';
import * as projectsService from '../services/projects';
import type { EditingProfile } from '../types/editingProfile';
import type { Project } from '../types/project';

function project(overrides: Partial<Project> = {}): Project {
  return {
    id: 'a'.repeat(32),
    name: 'Gaming Session',
    description: null,
    status: 'active',
    workspace_path: 'projects/' + 'a'.repeat(32),
    auto_clips_enabled: false,
    auto_clip_count: 5,
    auto_clip_max_duration_seconds: 60,
    auto_clip_profile: 'shorts',
    video_count: 1,
    clip_count: 0,
    created_at: '2026-10-13T14:00:00',
    updated_at: '2026-10-13T14:00:00',
    ...overrides,
  };
}

const PROFILES: EditingProfile[] = [
  {
    key: 'clean',
    label: 'Clean',
    description: 'Raw cut',
    aspect_ratio: 'original',
    captions: false,
    zoom: false,
    audio_normalization: false,
    max_duration_seconds: null,
    pacing: 'relaxed',
    hook: false,
  },
  {
    key: 'shorts',
    label: 'Shorts',
    description: 'Vertical captioned',
    aspect_ratio: '9:16',
    captions: true,
    zoom: true,
    audio_normalization: true,
    max_duration_seconds: 60,
    pacing: 'standard',
    hook: true,
  },
  {
    key: 'tiktok',
    label: 'TikTok',
    description: 'Vertical energetic',
    aspect_ratio: '9:16',
    captions: true,
    zoom: true,
    audio_normalization: true,
    max_duration_seconds: 60,
    pacing: 'punchy',
    hook: true,
  },
];

afterEach(() => {
  vi.restoreAllMocks();
});

describe('AutoClipsPanel', () => {
  it('renders the saved settings', async () => {
    vi.spyOn(editingProfilesService, 'listEditingProfiles').mockResolvedValue(PROFILES);

    render(<AutoClipsPanel project={project()} />);

    expect(screen.getByTestId('auto-clips-panel')).toBeInTheDocument();
    expect(screen.getByText(/Disabled/)).toBeInTheDocument();
    expect(screen.getByLabelText('Auto-clip count')).toHaveValue(5);
    expect(screen.getByLabelText('Auto-clip max duration seconds')).toHaveValue(60);
    expect(screen.getByLabelText('Auto-clip profile')).toHaveValue('shorts');
    await waitFor(() => {
      expect(screen.getByRole('option', { name: /TikTok/ })).toBeInTheDocument();
    });
  });

  it('saves toggled settings through updateProject', async () => {
    vi.spyOn(editingProfilesService, 'listEditingProfiles').mockResolvedValue(PROFILES);
    const updated = project({ auto_clips_enabled: true, auto_clip_count: 3 });
    const updateSpy = vi.spyOn(projectsService, 'updateProject').mockResolvedValue(updated);
    const onProjectChange = vi.fn();

    render(<AutoClipsPanel project={project()} onProjectChange={onProjectChange} />);

    await screen.findByRole('option', { name: /TikTok/ });
    fireEvent.click(screen.getByLabelText('Create top clips automatically'));
    fireEvent.change(screen.getByLabelText('Auto-clip count'), { target: { value: '3' } });
    fireEvent.change(screen.getByLabelText('Auto-clip profile'), { target: { value: 'tiktok' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save auto-clip settings' }));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(project().id, {
        auto_clips_enabled: true,
        auto_clip_count: 3,
        auto_clip_max_duration_seconds: 60,
        auto_clip_profile: 'tiktok',
      });
    });
    await waitFor(() => expect(onProjectChange).toHaveBeenCalledWith(updated));
    expect(await screen.findByText('Auto-clip settings saved.')).toBeInTheDocument();
  });

  it('rejects an invalid clip count before saving', async () => {
    vi.spyOn(editingProfilesService, 'listEditingProfiles').mockResolvedValue(PROFILES);
    const updateSpy = vi.spyOn(projectsService, 'updateProject');

    render(<AutoClipsPanel project={project()} />);

    fireEvent.change(screen.getByLabelText('Auto-clip count'), { target: { value: '0' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save auto-clip settings' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('at least 1');
    expect(updateSpy).not.toHaveBeenCalled();
  });

  it('applies to existing videos when enabled', async () => {
    vi.spyOn(editingProfilesService, 'listEditingProfiles').mockResolvedValue(PROFILES);
    const applySpy = vi
      .spyOn(projectsService, 'applyAutoClips')
      .mockResolvedValue({ clip_count: 2, status: 'queued' });
    const onClipsApplied = vi.fn();

    render(
      <AutoClipsPanel
        project={project({ auto_clips_enabled: true })}
        onClipsApplied={onClipsApplied}
      />,
    );

    fireEvent.click(screen.getByRole('button', { name: 'Apply to existing videos' }));

    await waitFor(() => expect(applySpy).toHaveBeenCalledWith(project().id));
    expect(await screen.findByText('Queued rendering for 2 clips.')).toBeInTheDocument();
    expect(onClipsApplied).toHaveBeenCalledTimes(1);
  });

  it('disables apply while auto clips are off', () => {
    vi.spyOn(editingProfilesService, 'listEditingProfiles').mockResolvedValue(PROFILES);

    render(<AutoClipsPanel project={project()} />);

    expect(screen.getByRole('button', { name: 'Apply to existing videos' })).toBeDisabled();
  });
});
