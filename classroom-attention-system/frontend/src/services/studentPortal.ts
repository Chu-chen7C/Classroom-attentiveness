import { api } from './api';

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
