import api, { apiUrl } from './api';

export type RtspMonitorState = 'idle' | 'connecting' | 'running' | 'error' | string;

export interface RtspConfig {
  configured: boolean;
  maskedUrl: string;
  analyzeIntervalMs: number;
  previewJpegQuality?: number;
  reconnectSec?: number;
  multiClassroom?: boolean;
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

export interface RtspWorkerInfo {
  classroomId: number | null;
  state: RtspMonitorState;
  maskedUrl?: string;
  hasSnapshot?: boolean;
  persist?: boolean;
  startedAt?: number;
}

export interface RtspStartPayload {
  classroomId?: number | string | null;
  sessionId?: string | null;
  persist?: boolean;
  monitorSessionId?: string | number;
  rtspUrl?: string;
}

type ClassroomKey = number | string | null | undefined;

function rtspUrl(path: string, classroomId?: ClassroomKey, cacheBust?: number): string {
  const params = new URLSearchParams();
  if (classroomId !== undefined && classroomId !== null && classroomId !== '') {
    params.set('classroomId', String(classroomId));
  }
  if (cacheBust !== undefined) params.set('t', String(cacheBust));
  const qs = params.toString();
  return `${apiUrl(path)}${qs ? `?${qs}` : ''}`;
}

export function getRtspSnapshotUrl(classroomId?: ClassroomKey, cacheBust?: number): string {
  return rtspUrl('/face/monitoring/rtsp/snapshot', classroomId, cacheBust ?? Date.now());
}

/** MJPEG 流直通地址：<img> 一次连接持续收帧，替代快照轮询 */
export function getRtspStreamUrl(classroomId?: ClassroomKey, cacheBust?: number): string {
  return rtspUrl('/face/monitoring/rtsp/stream', classroomId, cacheBust ?? Date.now());
}

export async function getRtspConfig(): Promise<RtspConfig> {
  return api.get<RtspConfig>('/face/monitoring/rtsp/config');
}

export async function startRtsp(payload: RtspStartPayload): Promise<{ message: string; status: RtspStatus }> {
  return api.post('/face/monitoring/rtsp/start', payload, { timeoutMs: 45000 });
}

export async function stopRtsp(classroomId?: ClassroomKey): Promise<{ message: string; status: RtspStatus }> {
  return api.post('/face/monitoring/rtsp/stop', { classroomId: classroomId ?? null });
}

export async function updateRtsp(payload: RtspStartPayload): Promise<{ message: string; status: RtspStatus }> {
  return api.post('/face/monitoring/rtsp/update', payload);
}

export async function getRtspStatus(classroomId?: ClassroomKey): Promise<RtspStatus> {
  return api.get<RtspStatus>(rtspUrl('/face/monitoring/rtsp/status', classroomId));
}

export async function getRtspLatest<T = any>(classroomId?: ClassroomKey): Promise<T> {
  return api.get<T>(rtspUrl('/face/monitoring/rtsp/latest', classroomId));
}

export async function getRtspWorkers(): Promise<{ workers: RtspWorkerInfo[]; count: number }> {
  return api.get('/face/monitoring/rtsp/workers');
}
