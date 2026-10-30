import api from './api';

export type RtspMonitorState = 'idle' | 'connecting' | 'running' | 'error' | string;

export interface RtspConfig {
  configured: boolean;
  maskedUrl: string;
  analyzeIntervalMs: number;
  previewJpegQuality?: number;
  reconnectSec?: number;
}

export interface RtspStatus {
  state: RtspMonitorState;
  error?: string;
  configured?: boolean;
  maskedUrl?: string;
  classroomId?: number | null;
  sessionId?: string | null;
  persist?: boolean;
  monitorSessionId?: string | null;
  frameWidth?: number;
  frameHeight?: number;
  lastAnalyzeTs?: number;
  startedAt?: number;
  analyzeCount?: number;
  hasSnapshot?: boolean;
  analyzeIntervalMs?: number;
}

export interface RtspStartPayload {
  classroomId?: number | string | null;
  sessionId?: string | null;
  persist?: boolean;
  monitorSessionId?: string | number;
  rtspUrl?: string;
}

function snapshotBaseUrl(): string {
  if (import.meta.env.DEV) {
    return '/api/face/monitoring/rtsp/snapshot';
  }
  const base = import.meta.env.VITE_API_URL || 'http://localhost:5000';
  return `${base}/api/face/monitoring/rtsp/snapshot`;
}

export function getRtspSnapshotUrl(cacheBust?: number): string {
  const t = cacheBust ?? Date.now();
  return `${snapshotBaseUrl()}?t=${t}`;
}

function streamBaseUrl(): string {
  if (import.meta.env.DEV) {
    return '/api/face/monitoring/rtsp/stream';
  }
  const base = import.meta.env.VITE_API_URL || 'http://localhost:5000';
  return `${base}/api/face/monitoring/rtsp/stream`;
}

/** MJPEG 流直通地址：<img> 一次连接持续收帧，替代快照轮询 */
export function getRtspStreamUrl(cacheBust?: number): string {
  const t = cacheBust ?? Date.now();
  return `${streamBaseUrl()}?t=${t}`;
}

export async function getRtspConfig(): Promise<RtspConfig> {
  return api.get<RtspConfig>('/face/monitoring/rtsp/config');
}

export async function startRtsp(payload: RtspStartPayload): Promise<{ message: string; status: RtspStatus }> {
  return api.post('/face/monitoring/rtsp/start', payload, { timeoutMs: 45000 });
}

export async function stopRtsp(): Promise<{ message: string; status: RtspStatus }> {
  return api.post('/face/monitoring/rtsp/stop', {});
}

export async function updateRtsp(payload: RtspStartPayload): Promise<{ message: string; status: RtspStatus }> {
  return api.post('/face/monitoring/rtsp/update', payload);
}

export async function getRtspStatus(): Promise<RtspStatus> {
  return api.get<RtspStatus>('/face/monitoring/rtsp/status');
}

export async function getRtspLatest<T = any>(): Promise<T> {
  return api.get<T>('/face/monitoring/rtsp/latest');
}
