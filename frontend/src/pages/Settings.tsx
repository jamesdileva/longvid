import { useEffect, useState } from 'react';
import { getSystemSettings } from '../services/settings';
import type { SystemSettings } from '../types/settings';

function yesNo(value: boolean): string {
  return value ? 'Yes' : 'No';
}

export default function Settings() {
  const [settings, setSettings] = useState<SystemSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    getSystemSettings()
      .then((loaded) => {
        if (!active) return;
        setSettings(loaded);
        setError(null);
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : 'Failed to load settings');
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  if (loading) {
    return (
      <section>
        <h1>Settings</h1>
        <p className="empty-note">Loading settings…</p>
      </section>
    );
  }
  if (error || !settings) {
    return (
      <section>
        <h1>Settings</h1>
        <p className="error-note" role="alert">
          {error ?? 'Failed to load settings'}
        </p>
      </section>
    );
  }

  return (
    <section data-testid="settings-page">
      <h1>Settings</h1>
      <p className="empty-note">
        Effective configuration from environment variables (LONGVID_*). Restart the app
        after changing them in your .env file. Values are read-only here.
      </p>

      <div className="panel">
        <h2>AI Providers</h2>
        <dl className="detail-grid" data-testid="settings-ai">
          <dt>LLM enabled</dt>
          <dd>{yesNo(settings.llm_enabled)}</dd>
          <dt>LLM provider</dt>
          <dd>{settings.llm_provider}</dd>
          <dt>LLM model</dt>
          <dd>{settings.llm_model}</dd>
          <dt>LLM host</dt>
          <dd>{settings.llm_host}</dd>
          <dt>Transcription</dt>
          <dd>
            {settings.transcription_provider} ({settings.whisper_model})
          </dd>
          <dt>Whisper device</dt>
          <dd>
            {settings.whisper_device} ({settings.whisper_compute_type}) ·{' '}
            {settings.cuda_device_count} CUDA device(s) detected
          </dd>
          <dt>Ollama GPU layers</dt>
          <dd>{settings.ollama_num_gpu === null ? 'Server default' : settings.ollama_num_gpu}</dd>
          <dt>FFmpeg encoder</dt>
          <dd>{settings.ffmpeg_encoder}</dd>
          <dt>Vision</dt>
          <dd>{settings.vision_provider}</dd>
          <dt>Multimodal analysis</dt>
          <dd>{yesNo(settings.multimodal_enabled)}</dd>
          <dt>Personalization weight</dt>
          <dd>{Math.round(settings.preference_max_weight * 100)}%</dd>
        </dl>
      </div>

      <div className="panel">
        <h2>Processing</h2>
        <dl className="detail-grid" data-testid="settings-processing">
          <dt>Job workers</dt>
          <dd>{settings.job_workers}</dd>
          <dt>Max job runtime</dt>
          <dd>{Math.round(settings.job_max_runtime_seconds / 3600)}h</dd>
          <dt>Folder watcher</dt>
          <dd>
            {yesNo(settings.watch_enabled)} (every {settings.watch_interval_seconds}s)
          </dd>
        </dl>
      </div>

      <div className="panel">
        <h2>System</h2>
        <dl className="detail-grid" data-testid="settings-system">
          <dt>API address</dt>
          <dd>
            {settings.host}:{settings.port}
          </dd>
          <dt>Data directory</dt>
          <dd>{settings.data_dir}</dd>
          <dt>Web interface</dt>
          <dd>{settings.web_enabled ? `Served by backend${settings.web_dist_dir ? ` (${settings.web_dist_dir})` : ''}` : 'Off (desktop/Vite only)'}</dd>
          <dt>FFmpeg</dt>
          <dd data-testid="settings-ffmpeg">{yesNo(settings.ffmpeg_available)}</dd>
          <dt>FFprobe</dt>
          <dd data-testid="settings-ffprobe">{yesNo(settings.ffprobe_available)}</dd>
        </dl>
      </div>
    </section>
  );
}
