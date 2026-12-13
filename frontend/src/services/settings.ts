import type { SystemSettings } from '../types/settings';
import { apiRequest } from './http';

/** Effective backend configuration (env-driven, read-only). */
export async function getSystemSettings(): Promise<SystemSettings> {
  return apiRequest<SystemSettings>('/settings');
}
