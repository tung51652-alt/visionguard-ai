import { api } from '@/lib/api';
import type { EvidenceUrls, Violation } from '@/types/product';

export const violationsApi = {
  list: (query = '') => api<Violation[]>(`/violations${query}`),
  evidence: (id: number) => api<EvidenceUrls>(`/violations/${id}/presigned-url`),
};
