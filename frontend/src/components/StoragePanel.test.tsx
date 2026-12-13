import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import StoragePanel from './StoragePanel';
import * as projectsService from '../services/projects';
import type { ProjectStorage } from '../types/project';

function storage(overrides: Partial<ProjectStorage> = {}): ProjectStorage {
  return {
    project_id: 'p-1',
    total_bytes: 3_000_000,
    categories: { source: 2_000_000, clips: 1_000_000, media: 0 },
    ...overrides,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('StoragePanel', () => {
  it('renders total and per-category usage', async () => {
    vi.spyOn(projectsService, 'getProjectStorage').mockResolvedValue(storage());

    render(<StoragePanel projectId="p-1" />);

    await waitFor(() => {
      expect(screen.getByTestId('storage-panel')).toBeInTheDocument();
    });
    expect(screen.getByTestId('storage-total')).toHaveTextContent('2.9 MB');
    expect(screen.getByText('Source videos')).toBeInTheDocument();
    expect(screen.getByText('1.9 MB')).toBeInTheDocument();
    expect(screen.getByText('Clips')).toBeInTheDocument();
  });

  it('cleans up unused files and reloads usage', async () => {
    const storageSpy = vi
      .spyOn(projectsService, 'getProjectStorage')
      .mockResolvedValueOnce(storage())
      .mockResolvedValue(storage({ total_bytes: 2_500_000, categories: { source: 2_000_000, clips: 500_000 } }));
    const cleanupSpy = vi
      .spyOn(projectsService, 'cleanupProject')
      .mockResolvedValue({ removed_files: 3, removed_bytes: 500_000 });

    render(<StoragePanel projectId="p-1" />);

    await waitFor(() => expect(screen.getByTestId('storage-total')).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: 'Clean up unused files' }));

    await waitFor(() => {
      expect(cleanupSpy).toHaveBeenCalledWith('p-1');
    });
    expect(await screen.findByText(/Removed 3 files \(488\.3 KB\)/)).toBeInTheDocument();
    await waitFor(() => {
      expect(storageSpy).toHaveBeenCalledTimes(2);
    });
    expect(screen.getByTestId('storage-total')).toHaveTextContent('2.4 MB');
  });

  it('shows backend errors', async () => {
    vi.spyOn(projectsService, 'getProjectStorage').mockRejectedValue(new Error('Project not found'));

    render(<StoragePanel projectId="p-1" />);

    expect(await screen.findByRole('alert')).toHaveTextContent('Project not found');
  });
});
