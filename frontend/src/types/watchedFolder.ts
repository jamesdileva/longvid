/** WatchedFolder contract types (mirror of backend Pydantic schemas). */

export interface WatchedFolder {
  id: number;
  project_id: string;
  path: string;
  enabled: boolean;
  imported_count: number;
  last_scan_at: string | null;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}
