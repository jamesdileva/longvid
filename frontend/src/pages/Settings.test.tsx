import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import Settings from './Settings';
import * as settingsService from '../services/settings';
import type { SystemSettings } from '../types/settings';

function settings(overrides: Partial<SystemSettings> = {}): SystemSettings {
  return {
    host: '127.0.0.1',
    port: 8790,
    web_enabled: false,
    web_dist_dir: null,
    data_dir: 'C:/data',
    llm_enabled: true,
    llm_provider: 'ollama',
    llm_model: 'llama3.2',
    llm_host: 'http://127.0.0.1:11434',
    transcription_provider: 'whisper',
    whisper_model: 'tiny',
    whisper_device: 'auto',
    whisper_compute_type: 'auto',
    cuda_device_count: 1,
    ollama_num_gpu: null,
    ffmpeg_encoder: 'auto',
    vision_provider: 'opencv',
    multimodal_enabled: true,
    preference_max_weight: 0.35,
    job_workers: 2,
    job_max_runtime_seconds: 14400,
    watch_enabled: true,
    watch_interval_seconds: 30,
    ffmpeg_available: true,
    ffprobe_available: true,
    ...overrides,
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('Settings page', () => {
  it('renders the effective AI and system configuration', async () => {
    vi.spyOn(settingsService, 'getSystemSettings').mockResolvedValue(settings());

    render(<Settings />);

    await waitFor(() => {
      expect(screen.getByTestId('settings-page')).toBeInTheDocument();
    });
    expect(screen.getByTestId('settings-ai')).toHaveTextContent('ollama');
    expect(screen.getByTestId('settings-ai')).toHaveTextContent('llama3.2');
    expect(screen.getByTestId('settings-ai')).toHaveTextContent('whisper (tiny)');
    expect(screen.getByTestId('settings-ai')).toHaveTextContent('1 CUDA device(s) detected');
    expect(screen.getByTestId('settings-processing')).toHaveTextContent('4h');
    expect(screen.getByTestId('settings-ffmpeg')).toHaveTextContent('Yes');
    expect(screen.getByTestId('settings-system')).toHaveTextContent('127.0.0.1:8790');
  });

  it('shows backend errors', async () => {
    vi.spyOn(settingsService, 'getSystemSettings').mockRejectedValue(new Error('offline'));

    render(<Settings />);

    expect(await screen.findByRole('alert')).toHaveTextContent('offline');
  });
});
