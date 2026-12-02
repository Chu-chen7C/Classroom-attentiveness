import { api } from './api';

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
    windowSeconds?: number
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

export async function startAttentionSession(
  classroomId: number,
  options?: { scheduleId?: number; courseDate?: string },
): Promise<{
    sessionId: string
    message?: string
}> {
  return api.post('/attention/session/start', {
    classroomId,
    ...(options?.scheduleId ? { scheduleId: options.scheduleId } : {}),
    ...(options?.courseDate ? { courseDate: options.courseDate } : {}),
  });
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
  stateType?: string
  score: number
  level: string
  confidence: number
  timestamp: string | null
  online?: boolean
  sampleCount?: number
}

export interface RealtimeAttentionSummary {
  enrolledCount?: number
  onlineCount?: number
  totalStudents: number
  avgScore: number
  highRate: number
  mediumRate: number
  lowRate: number
}

export const ATTENTION_SCORE_HIGH_MIN = 6.5
export const ATTENTION_SCORE_MEDIUM_MIN = 3.5

export interface AttentionScoringConfig {
  highMin: number
  mediumMin: number
}

const DEFAULT_SCORING: AttentionScoringConfig = {
  highMin: ATTENTION_SCORE_HIGH_MIN,
  mediumMin: ATTENTION_SCORE_MEDIUM_MIN,
};

let cachedScoring: AttentionScoringConfig = { ...DEFAULT_SCORING };
let scoringLoadPromise: Promise<AttentionScoringConfig> | null = null;

export async function loadAttentionScoringConfig(): Promise<AttentionScoringConfig> {
  if (!scoringLoadPromise) {
    scoringLoadPromise = api
      .get<AttentionScoringConfig>('/attention/scoring-config')
      .then((data) => {
        cachedScoring = {
          highMin: Number(data.highMin),
          mediumMin: Number(data.mediumMin),
        };
        return cachedScoring;
      })
      .catch(() => DEFAULT_SCORING);
  }
  return scoringLoadPromise;
}

export function getAttentionScoringConfig(): AttentionScoringConfig {
  return cachedScoring;
}

export function classifyAttentionScore(score: number): 'high' | 'medium' | 'low' {
  const { highMin, mediumMin } = cachedScoring;
  if (score >= highMin) return 'high';
  if (score >= mediumMin) return 'medium';
  return 'low';
}

export function attentionScoreStrokeColor(score: number): string {
  const { highMin, mediumMin } = cachedScoring;
  if (score >= highMin) return '#52c41a';
  if (score >= mediumMin) return '#faad14';
  return '#f5222d';
}

export async function getRealtimeAttention(classroomId: number, windowSeconds = 3): Promise<{
  records: RealtimeAttentionRecord[]
  summary: RealtimeAttentionSummary
  windowSeconds?: number
  staleSeconds?: number
  windowActive?: boolean
  windowStart?: string | null
  windowEnd?: string | null
  windowMinutes?: number
  dataSource?: string
}> {
  return api.get(`/attention/realtime/${classroomId}?windowSeconds=${windowSeconds}`);
}

export interface RealtimeTrendPoint {
  time: string
  timestamp: string
  value: number | null
  sampleCount: number
}

export async function getRealtimeAttentionTrend(
  classroomId: number,
  minutes = 60
): Promise<{ points: RealtimeTrendPoint[]; minutes: number; dataSource?: string }> {
  return api.get(`/attention/realtime/${classroomId}/trend?minutes=${minutes}`);
}

export async function getHistoryReview(
  classroomId: number,
  options?: { days?: number; limit?: number; onlyWithData?: boolean }
): Promise<{
    sessions: SessionData[]
    totalSessions: number
    overallStats: OverallStats
}> {
  const params = new URLSearchParams();
  if (options?.days) params.set('days', String(options.days));
  if (options?.limit) params.set('limit', String(options.limit));
  if (options?.onlyWithData !== undefined) {
    params.set('onlyWithData', options.onlyWithData ? 'true' : 'false');
  }
  const query = params.toString();
  return api.get(`/attention/review/${classroomId}${query ? `?${query}` : ''}`);
}

export interface AttentionAlert {
  code: string
  level: 'info' | 'warning' | 'critical' | string
  title: string
  detail: string
  students?: Array<{ studentId: string; name: string; avgScore: number; samples: number }>
}

export interface AttentionAlertsResponse {
  classroomId: string
  windowMinutes: number
  source: string
  generatedAt: string
  metrics: { samples: number; avgScore: number | null; highRate: number; lastAt: string | null }
  alerts: AttentionAlert[]
}

/** 实时课堂警报：近 N 分钟低专注 / 姿态 / 识别率提示 */
export async function getAttentionAlerts(
  classroomId: number,
  windowMinutes = 10
): Promise<AttentionAlertsResponse> {
  return api.get<AttentionAlertsResponse>(
    `/attention/alerts?classroomId=${classroomId}&windowMinutes=${windowMinutes}`
  );
}
