export interface Camera {
  id: number;
  camera_key: string;
  name: string;
  source: string;
  source_type: 'USB' | 'RTSP' | 'HTTP' | 'VIDEO_FILE';
  location_desc: string | null;
  status: string;
  zone_enabled: boolean;
  fall_enabled: boolean;
  ppe_enabled: boolean;
  config_revision: number;
  applied_revision: number | null;
  config_status: 'PENDING' | 'APPLIED' | 'FAILED' | 'OFFLINE';
  config_error: string | null;
  processing_fps: number | null;
  latency_ms: number | null;
  last_frame_at: string | null;
}

export interface Violation {
  id: number;
  event_id: string;
  camera_id: number;
  track_id: string;
  detected_time: string;
  violation_type: string;
  severity_level: string;
  confidence: number | null;
  zone_id: number | null;
  violation_codes: string[] | null;
  evidence_status: string;
  status: string;
}

export interface EvidenceUrls {
  violation_id: number;
  image_url: string | null;
  video_url: string | null;
}

export interface ReportSummary {
  total_violations: number;
  total_cameras: number;
  total_users: number;
  violations_by_type: { violation_type: string; count: number }[];
  violations_by_camera: { camera_id: number; camera_name: string; count: number }[];
}

export interface Zone {
  id: number;
  camera_id: number;
  name: string;
  polygon_json: number[][];
  is_active: boolean;
}
