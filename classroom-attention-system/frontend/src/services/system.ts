import { api } from './api';

export interface SystemMetrics {
  runtime: {
    uptimeSeconds: number;
    fps60s: number;
    framesTotal: number;
    framesBusy: number;
    framesError: number;
    inferenceAvgMs: number | null;
    inferenceMaxMs: number | null;
    persistBehaviorRows: number;
    persistAttentionRows: number;
    lastFrameAt: string | null;
    lastPersistAt: string | null;
    lastError: string | null;
  };
  database: {
    pool_size: number;
    active_connections: number;
    max_size: number;
    recycle_time: number;
  };
  process: { pid: number; threads: number };
}

export const getSystemMetrics = () => api.get<SystemMetrics>('/system/metrics');
