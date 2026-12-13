/** System settings contract (mirror of backend SystemSettingsRead). */

export interface SystemSettings {
  host: string;
  port: number;
  web_enabled: boolean;
  web_dist_dir: string | null;
  data_dir: string;
  llm_enabled: boolean;
  llm_provider: string;
  llm_model: string;
  llm_host: string;
  transcription_provider: string;
  whisper_model: string;
  whisper_device: string;
  whisper_compute_type: string;
  cuda_device_count: number;
  ollama_num_gpu: number | null;
  ffmpeg_encoder: string;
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
