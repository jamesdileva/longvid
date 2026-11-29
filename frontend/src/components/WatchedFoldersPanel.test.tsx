import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import WatchedFoldersPanel from './WatchedFoldersPanel';
import * as watchedFoldersService from '../services/watchedFolders';
import type { Video } from '../types/video';
import type { WatchedFolder } from '../types/watchedFolder';

function video(overrides: Partial<Video> = {}): Video {
  return {
    id: 11,
    project_id: 'p-1',
    filename: 'stream.mp4',
    status: 'ready',
    duration_seconds: null,
    width: null,
    height: null,
    fps: null,
    video_codec: null,
    audio_codec: null,
    sample_rate: null,
    channels: null,
    file_size_bytes: null,
    audio_path: null,
    content_profile: 'general',
    thumbnail_url: null,
    preview_url: null,
    created_at: '2026-11-29T10:00:00Z',
    updated_at: '2026-11-29T10:00:00Z',
    ...overrides,
  };
}

function folder(overrides: Partial<WatchedFolder> = {}): WatchedFolder {
  return {
    id: 3,
    project_id: 'p-1',
    path: 'D:/Recordings',
    enabled: true,
    imported_count: 2,
    last_scan_at: '2026-11-29T10:00:00Z',
    last_error: null,
    created_at: '2026-11-29T09:00:00Z',
    updated_at: '2026-11-29T10:00:00Z',
    ...overrides,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('WatchedFoldersPanel', () => {
  it('renders watched folders with status and import count', async () => {
    vi.spyOn(watchedFoldersService, 'listWatchedFolders').mockResolvedValue([folder()]);

    render(<WatchedFoldersPanel projectId="p-1" />);

    await waitFor(() => {
      expect(screen.getByTestId('watched-folders-list')).toBeInTheDocument();
    });
    expect(screen.getByText('D:/Recordings')).toBeInTheDocument();
    expect(screen.getByText('watching')).toBeInTheDocument();
    expect(screen.getByText(/2 videos imported/)).toBeInTheDocument();
  });

  it('shows the empty state without folders', async () => {
    vi.spyOn(watchedFoldersService, 'listWatchedFolders').mockResolvedValue([]);

    render(<WatchedFoldersPanel projectId="p-1" />);

    await waitFor(() => {
      expect(screen.getByTestId('watched-folders-empty')).toBeInTheDocument();
    });
  });

  it('watches a typed folder path', async () => {
    vi.spyOn(watchedFoldersService, 'listWatchedFolders').mockResolvedValue([]);
    const addSpy = vi
      .spyOn(watchedFoldersService, 'addWatchedFolder')
      .mockResolvedValue(folder({ path: 'D:/Captures' }));

    render(<WatchedFoldersPanel projectId="p-1" />);
    await waitFor(() => {
      expect(screen.getByTestId('watched-folders-empty')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Watched folder path'), {
      target: { value: 'D:/Captures' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Watch folder' }));

    await waitFor(() => {
      expect(addSpy).toHaveBeenCalledWith('p-1', 'D:/Captures');
      expect(screen.getByText('D:/Captures')).toBeInTheDocument();
    });
  });

  it('scan now reports imported videos to the parent', async () => {
    vi.spyOn(watchedFoldersService, 'listWatchedFolders').mockResolvedValue([folder()]);
    vi.spyOn(watchedFoldersService, 'scanWatchedFolder').mockResolvedValue([video()]);
    const onVideosChanged = vi.fn();

    render(<WatchedFoldersPanel projectId="p-1" onVideosChanged={onVideosChanged} />);
    const row = await screen.findByTestId('watched-folders-list');
    fireEvent.click(within(row).getByRole('button', { name: 'Scan now' }));

    await waitFor(() => {
      expect(onVideosChanged).toHaveBeenCalled();
    });
  });

  it('scan now does not refresh the parent when nothing was imported', async () => {
    vi.spyOn(watchedFoldersService, 'listWatchedFolders').mockResolvedValue([folder()]);
    vi.spyOn(watchedFoldersService, 'scanWatchedFolder').mockResolvedValue([]);
    const onVideosChanged = vi.fn();

    render(<WatchedFoldersPanel projectId="p-1" onVideosChanged={onVideosChanged} />);
    const row = await screen.findByTestId('watched-folders-list');
    fireEvent.click(within(row).getByRole('button', { name: 'Scan now' }));

    await waitFor(() => {
      expect(watchedFoldersService.scanWatchedFolder).toHaveBeenCalledWith(3);
    });
    expect(onVideosChanged).not.toHaveBeenCalled();
  });

  it('pauses and resumes a folder', async () => {
    vi.spyOn(watchedFoldersService, 'listWatchedFolders').mockResolvedValue([folder()]);
    const updateSpy = vi
      .spyOn(watchedFoldersService, 'updateWatchedFolder')
      .mockResolvedValue(folder({ enabled: false }));

    render(<WatchedFoldersPanel projectId="p-1" />);
    const row = await screen.findByTestId('watched-folders-list');
    fireEvent.click(within(row).getByRole('button', { name: 'Pause' }));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(3, false);
      expect(screen.getByText('paused')).toBeInTheDocument();
    });
  });

  it('removes a folder from the list', async () => {
    vi.spyOn(watchedFoldersService, 'listWatchedFolders').mockResolvedValue([folder()]);
    vi.spyOn(watchedFoldersService, 'deleteWatchedFolder').mockResolvedValue(undefined);

    render(<WatchedFoldersPanel projectId="p-1" />);
    const row = await screen.findByTestId('watched-folders-list');
    fireEvent.click(within(row).getByRole('button', { name: 'Remove' }));

    await waitFor(() => {
      expect(screen.getByTestId('watched-folders-empty')).toBeInTheDocument();
    });
  });
});
