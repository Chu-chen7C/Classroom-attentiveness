import { api, apiUrl } from './api';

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
  boundSessions: {
    sessionId: string;
    startTime: string | null;
    endTime: string | null;
    avgScore: number | null;
    status: string;
  }[];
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

function filenameFromDisposition(header: string | null, fallback: string): string {
  if (!header) return fallback;
  const utf8 = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (utf8?.[1]) {
    try {
      return decodeURIComponent(utf8[1]);
    } catch {
      return fallback;
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(header);
  return plain?.[1] || fallback;
}

/** 下载某门课某次课的课后报告（xlsx） */
export async function downloadCourseReport(scheduleId: string, date: string): Promise<void> {
  const response = await fetch(
    apiUrl(`/schedules/${scheduleId}/report?date=${encodeURIComponent(date)}`),
    { credentials: 'include' },
  );
  if (!response.ok) {
    let text = '导出失败';
    try {
      const data = await response.json();
      text = data?.error || text;
    } catch {
      // 非 JSON 响应，保留默认文案
    }
    throw new Error(text);
  }
  const blob = await response.blob();
  const filename = filenameFromDisposition(
    response.headers.get('Content-Disposition'),
    `课后报告_${date}.xlsx`,
  );
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export interface CourseQuality {
  window: {
    date: string;
    startTime: string;
    endTime: string;
    totalMinutes: number;
  };
  summary: {
    frames: number;
    identifiedFrames: number;
    coverageRate: number;
    avgConfidence: number | null;
    coveredMinutes: number;
    totalMinutes: number;
    studentCount: number;
  };
  students: {
    id: string;
    studentNumber: string;
    name: string;
    minutes: number;
    samples: number;
    coverageRate: number;
  }[];
  lowCoverageStudents: {
    id: string;
    studentNumber: string;
    name: string;
    minutes: number;
    coverageRate: number;
  }[];
  regions: {
    band: number;
    label: string;
    frames: number;
    avgScore: number | null;
    students: number;
  }[];
  notes: string[];
}

/** 某门课某次课的数据可靠性 / 公平性指标 */
export const getCourseQuality = (scheduleId: string, date: string) =>
  api.get<CourseQuality>(`/schedules/${scheduleId}/quality?date=${encodeURIComponent(date)}`);

export interface CourseEngagement {
  window: { date: string; startTime: string; endTime: string };
  source: string;
  series: {
    studentId: string;
    name: string;
    avgScore: number | null;
    answered: number;
    interactionScore: number;
    correct: number;
  }[];
  summary: {
    students: number;
    participants: number;
    nonParticipants: number;
    avgScoreWithInteraction: number | null;
    avgScoreWithoutInteraction: number | null;
    correlationScore: number | null;
    correlationAnswered: number | null;
  };
  insight: string;
}

/** 某门课某次课的「专注 × 互动」关联 */
export const getCourseEngagement = (scheduleId: string, date: string) =>
  api.get<CourseEngagement>(`/schedules/${scheduleId}/engagement?date=${encodeURIComponent(date)}`);
