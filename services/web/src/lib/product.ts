import { api } from './api';
import type { ReportSummary } from '@/types/product';

export const reportsApi = { summary: () => api<ReportSummary>('/reports/summary') };
