/** System settings contract (mirror of backend SystemSettingsRead). */

export interface SystemSettings {
  host: string;
  port: number;
  data_dir: string;
  llm_enabled: boolean;
  llm_provider: string;
  llm_model: string;
  llm_host: string;
  transcription_provider: string;
  whisper_model: string;
  vision_provider: string;
  multimodal_enabled: boolean;
  preference_max_weight: number;
  job_workers: number;
  job_max_runtime_seconds: number;
  watch_enabled: boolean;
  watch_interval_seconds: number;
  ffmpeg_available: boolean;
  ffprobe_available: boolean;
}
