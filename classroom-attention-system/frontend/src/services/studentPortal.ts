import { api, apiUrl } from './api';

export interface StudentProfile {
  id: string;
  number: string;
  name: string;
  classroomName: string;
}

export interface StudentSessionSummary {
  id: string;
  sessionId: string;
  startTime: string | null;
  endTime: string | null;
  date: string;
  durationMinutes: number;
  focusMinutes: number;
  coverageRate: number;
  avgScore: number | null;
  level: 'high' | 'medium' | 'low' | 'none';
}

export interface StudentOverview {
  student: StudentProfile;
  today: {
    date: string;
    focusMinutes: number;
    avgScore: number | null;
    interactions: number;
  };
  streakDays: number;
  consent: {
    granted: boolean;
    grantedAt: string | null;
    version: string | null;
  };
  mustChangePassword: boolean;
  latestSession: StudentSessionSummary | null;
  timeline: { label: string; score: number | null; level: string; state: string }[];
  suggestion: string;
  nextCourse: {
    courseName: string;
    weekdayLabel: string;
    sectionStart: number;
    sectionEnd: number;
    startAt: string;
    location: string;
  } | null;
}

export interface StudentSessionDetail {
  session: StudentSessionSummary & { startTime: string | null; endTime: string | null };
  classAvg: number | null;
  series: { label: string; score: number | null; level: string; state: string }[];
  composition: { state: string; minutes: number; ratio: number }[];
  interactions: {
    title: string;
    stem: string;
    type: string;
    isCorrect: boolean;
    score: number;
    answeredAt: string | null;
  }[];
}

export interface StudentGrowth {
  weeks: {
    label: string;
    startDate: string;
    focusMinutes: number;
    avgScore: number | null;
    interactions: number;
    accuracy: number;
  }[];
  current: {
    label?: string;
    focusMinutes?: number;
    avgScore?: number | null;
    interactions?: number;
    accuracy?: number;
  };
  previous: { focusMinutes?: number };
  deltaMinutes: number;
  streakDays: number;
}

export interface StudentInteractionSummary {
  totalScore: number;
  answered: number;
  correct: number;
  accuracy: number;
  items: {
    title: string;
    date: string | null;
    stem: string;
    type: string;
    isCorrect: boolean;
    score: number;
    answeredAt: string | null;
  }[];
}

export const getMyOverview = () => api.get<StudentOverview>('/student-portal/overview');

export const getMySessions = (days = 365, limit = 20) =>
  api.get<StudentSessionSummary[]>(`/student-portal/sessions?days=${days}&limit=${limit}`);

export const getMySessionDetail = (sessionId: string) =>
  api.get<StudentSessionDetail>(`/student-portal/sessions/${encodeURIComponent(sessionId)}`);

export const getMyGrowth = (weeks = 12) =>
  api.get<StudentGrowth>(`/student-portal/growth?weeks=${weeks}`);

export const getMyInteractions = (limit = 30) =>
  api.get<StudentInteractionSummary>(`/student-portal/interactions?limit=${limit}`);

export interface ConsentStatus {
  granted: boolean;
  grantedAt: string | null;
  version: string | null;
  notice: string;
}

export const getMyConsent = () => api.get<ConsentStatus>('/student-portal/consent');

export const grantMyConsent = () =>
  api.post<{ message: string; version: string }>('/student-portal/consent', { agreed: true });

export const changeMyPassword = (oldPassword: string, newPassword: string) =>
  api.post<{ message: string }>('/student-portal/password', { oldPassword, newPassword });

export interface WeeklyReportSummary {
  weekStart: string;
  weekEnd: string;
  label: string;
  focusMinutes: number;
  avgScore: number | null;
  interactions: number;
  accuracy: number;
  hasData: boolean;
}

export interface WeeklyReportDetail {
  weekStart: string;
  weekEnd: string;
  label: string;
  stats: {
    focusMinutes: number;
    avgScore: number | null;
    interactions: number;
    accuracy: number;
  };
  daily: { date: string; label: string; weekday: string; minutes: number; avgScore: number | null }[];
  previous: { focusMinutes: number };
  deltaMinutes: number;
  suggestion: string;
}

export const getMyWeeklyReports = (weeks = 8) =>
  api.get<WeeklyReportSummary[]>(`/student-portal/weekly-reports?weeks=${weeks}`);

export const getMyWeeklyReportDetail = (weekStart: string) =>
  api.get<WeeklyReportDetail>(`/student-portal/weekly-reports/${encodeURIComponent(weekStart)}`);

export interface WeeklyShare {
  token: string;
  path: string;
  expiresAt: string;
  days: number;
}

export const createWeeklyShare = () =>
  api.post<WeeklyShare>('/student-portal/weekly-card/share');

export const revokeWeeklyShare = (token: string) =>
  api.delete<{ message: string }>(`/student-portal/weekly-card/share/${encodeURIComponent(token)}`);

export interface WeeklyShareStatus {
  token: string;
  viewCount: number;
  expiresAt: string | null;
  revoked: boolean;
  expired: boolean;
  active: boolean;
}

export const getWeeklyShareStatus = (token: string) =>
  api.get<WeeklyShareStatus>(`/student-portal/weekly-card/share/${encodeURIComponent(token)}`);

export interface PublicWeeklyReport {
  displayName: string;
  classroomName: string;
  range: string;
  stats: {
    focusMinutes: number;
    interactions: number;
    accuracy: number;
    streakDays: number;
  };
  daily: { label: string; weekday: string; minutes: number }[];
  suggestion: string;
  expiresAt: string | null;
  viewCount: number;
  privacyNote: string;
}

export const getPublicWeeklyReport = (token: string) =>
  api.get<PublicWeeklyReport>(`/public/weekly-report/${encodeURIComponent(token)}`);

/** 下载「我的课堂周报」PNG（可保存/分享） */
export async function downloadWeeklyCard(): Promise<void> {
  const response = await fetch(apiUrl('/student-portal/weekly-card'), {
    credentials: 'include',
  });
  if (!response.ok) {
    let text = '生成周报失败';
    try {
      const data = await response.json();
      text = data?.error || text;
    } catch {
      // 非 JSON 响应，保留默认文案
    }
    throw new Error(text);
  }
  const blob = await response.blob();
  const disposition = response.headers.get('Content-Disposition') || '';
  const match = /filename\*?=(?:UTF-8''|")?([^";]+)/i.exec(disposition);
  const filename = match
    ? decodeURIComponent(match[1].replace(/"/g, ''))
    : `课堂周报_${new Date().toISOString().slice(0, 10)}.png`;
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}
