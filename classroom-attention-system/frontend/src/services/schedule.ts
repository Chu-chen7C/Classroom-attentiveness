import { api } from './api';

export interface ScheduleItem {
  id: string;
  courseName: string;
  lecturer: string;
  location: string;
  classroomId: string;
  classroomName: string;
  /** 1=周一 ... 7=周日 */
  weekday: number;
  /** 1..12 */
  sectionStart: number;
  sectionEnd: number;
  startDate: string | null;
  endDate: string | null;
  color: string;
}

export interface SchedulePayload {
  courseName: string;
  lecturer?: string;
  location?: string;
  classroomId: string;
  weekday: number;
  sectionStart: number;
  sectionEnd: number;
  startDate: string;
  endDate?: string | null;
  color?: string;
}

export const listSchedules = () => api.get<ScheduleItem[]>('/schedules');

export const createSchedule = (payload: SchedulePayload) =>
  api.post<{ message: string; schedule: ScheduleItem }>('/schedules', payload);

export const updateSchedule = (id: string, payload: SchedulePayload) =>
  api.put<{ message: string; schedule: ScheduleItem }>(`/schedules/${id}`, payload);

export const deleteSchedule = (id: string) =>
  api.delete<{ message: string }>(`/schedules/${id}`);

export interface CourseStudentRow {
  id: string;
  studentNumber: string;
  name: string;
  samples: number;
  avgScore: number | null;
  level: 'high' | 'medium' | 'low' | 'none';
  highCount: number;
  mediumCount: number;
  lowCount: number;
  highRate: number;
  lastRecordedAt: string | null;
  dominantState: string;
}

export interface CourseDataResponse {
  schedule: ScheduleItem;
  window: {
    date: string;
    startTime: string;
    endTime: string;
    startAt: string;
    endAt: string;
  };
  source: 'behavior' | 'attention';
  summary: {
    students: number;
    recordedStudents: number;
    samples: number;
    avgScore: number | null;
    highCount: number;
    mediumCount: number;
    lowCount: number;
    highRate: number;
    mediumRate: number;
    lowRate: number;
  };
  students: CourseStudentRow[];
}

/** 某门课在指定日期、指定节次窗口内的逐学生专注度 */
export const getCourseData = (id: string, date: string) =>
  api.get<CourseDataResponse>(`/schedules/${id}/data?date=${encodeURIComponent(date)}`);

export interface StudentSeriesPoint {
  minute: number;
  label: string;
  score: number | null;
  level: 'high' | 'medium' | 'low' | 'none';
  samples: number;
  stateKey: string;
  state: string;
}

export interface StudentDetailResponse {
  schedule: ScheduleItem;
  window: {
    date: string;
    startTime: string;
    endTime: string;
    startAt: string;
    endAt: string;
  };
  student: { id: string; studentNumber: string; name: string };
  source: 'behavior' | 'attention';
  summary: {
    avgScore: number | null;
    level: 'high' | 'medium' | 'low' | 'none';
    samples: number;
    coverageRate: number;
    coveredMinutes: number;
    totalMinutes: number;
    highMinutes: number;
    mediumMinutes: number;
    lowMinutes: number;
    distractCount: number;
    distractMinutes: number;
    longestFocusMinutes: number;
    volatility: number;
    avgConfidence: number | null;
    lastRecordedAt: string | null;
  };
  comparison: {
    classAvg: number | null;
    classHighRate: number;
    delta: number | null;
    percentile: number | null;
  };
  series: StudentSeriesPoint[];
  composition: { state: string; minutes: number; ratio: number }[];
  lowSegments: { start: string; end: string; minutes: number; avgScore: number | null }[];
  events: { type: string; label: string; start: string; end: string; minutes: number }[];
  trend: { date: string; label: string; avgScore: number | null; samples: number }[];
  insight: { headline: string; detail: string; suggestion: string };
}

/** 单个学生在某次课程时间窗内的专注画像 */
export const getStudentDetail = (scheduleId: string, studentId: string, date: string) =>
  api.get<StudentDetailResponse>(
    `/schedules/${scheduleId}/students/${studentId}?date=${encodeURIComponent(date)}`,
  );
