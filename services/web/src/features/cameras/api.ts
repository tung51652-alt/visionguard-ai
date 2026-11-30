import { api, apiBlob } from '@/lib/api';
import type { Camera, Zone } from '@/types/product';

export const camerasApi = {
  list: () => api<Camera[]>('/cameras'),
  create: (input: Partial<Camera>) => api<Camera>('/cameras', { method: 'POST', body: JSON.stringify(input) }),
  update: (id: number, input: Partial<Camera>) => api<Camera>(`/cameras/${id}`, { method: 'PATCH', body: JSON.stringify(input) }),
  remove: (id: number) => api(`/cameras/${id}`, { method: 'DELETE' }),
  models: (id: number, input: Partial<Pick<Camera, 'ppe_enabled' | 'fall_enabled' | 'zone_enabled'>>) =>
    api<Camera>(`/cameras/${id}/models`, { method: 'PATCH', body: JSON.stringify(input) }),
  frame: (id: number, overlay: boolean) => apiBlob(`/cameras/${id}/stream?overlay=${overlay}`),
};

export const zonesApi = {
  list: (cameraId: number) => api<Zone[]>(`/zones?camera_id=${cameraId}`),
  create: (cameraId: number, name: string, polygon: number[][]) => api<Zone>('/zones', { method: 'POST', body: JSON.stringify({ camera_id: cameraId, name, polygon_json: polygon, is_active: true }) }),
  update: (zone: Zone, input: Partial<Pick<Zone, 'name' | 'polygon_json' | 'is_active'>>) => api<Zone>(`/zones/${zone.id}`, { method: 'PATCH', body: JSON.stringify(input) }),
  remove: (id: number) => api<void>(`/zones/${id}`, { method: 'DELETE' }),
};
