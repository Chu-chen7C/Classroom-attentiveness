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
