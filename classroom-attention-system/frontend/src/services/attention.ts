import { api } from './api';

const debugLog = (message: string, data: Record<string, unknown>, hypothesisId: string) => {
  // #region agent log
  fetch('http://127.0.0.1:7477/ingest/35d9631c-f20d-4a6f-b8f5-3cb1894ce70e',{method:'POST',headers:{'Content-Type':'application/json','X-Debug-Session-Id':'07de84'},body:JSON.stringify({sessionId:'07de84',runId:'pre-fix',hypothesisId: hypothesisId,location:'frontend/src/services/attention.ts',message,data,timestamp:Date.now()})}).catch(()=>{});
  // #endregion
};

export interface AttentionTimelineRecord {
    id: string
    stateType: string
    attentionScore: number
    startTime: string | null
    endTime: string | null
    durationSeconds: number
    stateDetails: string | null
    student: {
        id: string
        name: string
        studentNumber: string
    } | null
}

export interface TimelineSummary {
    totalRecords: number
    avgScore: number
    highRate: number
    mediumRate: number
    lowRate: number
    stateDistribution: Array<{
        stateType: string
        count: number
        avgScore: number
    }>
}

export interface SessionData {
    id: string
    sessionId: string
    classroomName: string
    startTime: string | null
    endTime: string | null
    status: string
    totalRecords: number | null
    avgScore: number
    highRate: number
    mediumRate: number
    lowRate: number
    students: Array<{
        student_number: string
        real_name: string
        avg_score: number
        record_count: number
        high_count: number
        medium_count: number
        low_count: number
    }>
    timeline: Array<{
        state_type: string
        attention_score: number
        start_time: string | null
        end_time: string | null
        duration_seconds: number
        state_details: string | null
        real_name: string
    }>
}

export interface OverallStats {
    totalSessions: number
    totalRecords: number
    uniqueStudents: number
    overallAvgScore: number
    topStudents: Array<{
        studentNumber: string
        name: string
        avgScore: number
        recordCount: number
    }>
}

export async function getAttentionTimeline(
  classroomId: number,
  options?: { studentId?: number; days?: number }
): Promise<{
    records: AttentionTimelineRecord[]
    summary: TimelineSummary
    totalRecords: number
}> {
  // @ts-ignore
  const params = new URLSearchParams();
  if (options?.studentId) params.append('studentId', String(options.studentId));
  if (options?.days) params.append('days', String(options.days));
  return api.get(`/attention/timeline?classroomId=${classroomId}&${params.toString()}`);
}

export async function startAttentionSession(classroomId: number): Promise<{
    sessionId: string
    message?: string
}> {
  return api.post('/attention/session/start', { classroomId });
}

export async function stopAttentionSession(sessionId: string): Promise<{
    message?: string
    summary?: Record<string, unknown>
}> {
  return api.post(`/attention/session/${encodeURIComponent(sessionId)}/stop`, {});
}

export interface FocusStatDailyRow {
    id: string
    studentId: string
    studentName: string
    studentNumber: string
    statDate: string
    behaviorSamples: number
    avgAttentionScore: number | null
    highCount: number
    mediumCount: number
    lowCount: number
    focusRate: number | null
    anomalyCount: number
    updatedAt: string | null
}

export async function getFocusStatDaily(
  classroomId: number,
  days?: number
): Promise<{ records: FocusStatDailyRow[]; total: number }> {
  // @ts-ignore
  const q = new URLSearchParams({ classroomId: String(classroomId) });
  if (days != null) q.append('days', String(days));
  return api.get(`/attention/focus-stat/daily?${q.toString()}`);
}

export async function rollupFocusStatDaily(
  classroomId: number,
  date?: string
): Promise<{ message?: string; classroomId?: number; statDate?: string; rowCount?: number }> {
  return api.post('/attention/focus-stat/rollup', { classroomId, date });
}

export async function saveDetectionRecord(data: {
    classroomId?: number
    sessionId?: string
    faces: Array<{
        studentId?: string | number
        isRegistered: boolean
        state: string
        attentionScore: number
        stateDetails?: string
    }>
}): Promise<{ message: string; savedCount: number; totalCount: number }> {
  return api.post('/attention/save-record', data);
}

export interface RealtimeAttentionRecord {
  id: string
  studentId: string
  studentName: string
  expression: string
  posture: string
  score: number
  level: string
  confidence: number
  timestamp: string
}

export interface RealtimeAttentionSummary {
  totalStudents: number
  avgScore: number
  highRate: number
  mediumRate: number
  lowRate: number
}

export async function getRealtimeAttention(classroomId: number): Promise<{
  records: RealtimeAttentionRecord[]
  summary: RealtimeAttentionSummary
}> {
  debugLog('get_realtime_attention_request', { classroomId }, 'H4');
  try {
    const resp = await api.get(`/attention/realtime/${classroomId}`);
    debugLog('get_realtime_attention_success', {
      classroomId,
      records: (resp as any)?.records?.length ?? 0,
    }, 'H4');
    return resp;
  } catch (err: any) {
    debugLog('get_realtime_attention_failed', {
      classroomId,
      error: err?.message || err?.error || String(err),
      code: err?.code ?? null,
    }, 'H4');
    throw err;
  }
}

export async function getHistoryReview(
  classroomId: number,
  options?: { days?: number }
): Promise<{
    sessions: SessionData[]
    totalSessions: number
    overallStats: OverallStats
}> {
  const params = options?.days ? `?days=${options.days}` : '';
  return api.get(`/attention/review/${classroomId}${params}`);
}
