import { api, apiUrl } from './api';

export interface Student {
    id: string
    studentId: string
    name: string
    seatRow: number | null
    seatCol: number | null
    faceRegistered: boolean
    joinTime: string | null
}

export async function getStudents(classroomId: string): Promise<Student[]> {
  return api.get(`/students?classroomId=${classroomId}`);
}

export async function addStudent(data: {
    studentId: string
    name: string
    classroomId: string
    seatRow?: number
    seatCol?: number
}): Promise<{ id: string; message: string }> {
  return api.post('/students', data);
}

export async function updateStudent(
  id: string,
  data: Partial<Student>
): Promise<{ message: string }> {
  return api.put(`/students/${id}`, data);
}

export async function deleteStudent(id: string): Promise<{ message: string }> {
  return api.delete(`/students/${id}`);
}

export async function batchImportStudents(
  classroomId: string,
  file: File
): Promise<{ message: string; importedCount: number }> {
  const formData = new FormData();
  formData.append('classroomId', classroomId);
  formData.append('file', file);
  return api.post('/students/import', formData);
}

export interface BatchImportImagesResult {
  message: string
  importedCount: number
  imageCount: number
  newStudentCount?: number
  skipped?: string[]
  skippedCount?: number
}

function getApiBase(path: string): string {
  return apiUrl(path);
}

/** 导出学生名单 Excel，文件名为「班级名称+学生名单.xlsx」 */
export async function exportStudentsExcel(
  classroomId: string,
  fallbackClassName?: string
): Promise<void> {
  const url = getApiBase(`/students/export?classroomId=${encodeURIComponent(classroomId)}`);
  const resp = await fetch(url, { credentials: 'include' });
  if (!resp.ok) {
    let err: { error?: string } = { error: '导出失败' };
    try {
      err = await resp.json();
    } catch {
      /* ignore */
    }
    throw err;
  }

  const blob = await resp.blob();
  let filename = fallbackClassName ? `${fallbackClassName}学生名单.xlsx` : '学生名单.xlsx';

  const disposition = resp.headers.get('Content-Disposition');
  if (disposition) {
    const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    const plainMatch = disposition.match(/filename="?([^";]+)"?/i);
    if (utf8Match?.[1]) {
      filename = decodeURIComponent(utf8Match[1]);
    } else if (plainMatch?.[1]) {
      filename = plainMatch[1];
    }
  }

  const objectUrl = window.URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.URL.revokeObjectURL(objectUrl);
}

export async function batchImportStudentsFromImages(
  classroomId: string,
  files: File[],
  options: { timeoutMs?: number } = {}
): Promise<BatchImportImagesResult> {
  const formData = new FormData();
  formData.append('classroomId', classroomId);
  files.forEach((f) => formData.append('images', f));
  return api.post('/students/import/images', formData, {
    timeoutMs: options.timeoutMs ?? 300000,
  });
}

export async function registerFace(
  studentId: string,
  image: string | string[],
  options: { timeoutMs?: number } = {}
): Promise<{
    message: string
    features: number[]
    featureCount: number
    sampleCount?: number
    rejectedSamples?: number
    templateCount?: number
}> {
  if (Array.isArray(image)) {
    return api.post('/students/face/register', { studentId, images: image }, { timeoutMs: options.timeoutMs });
  }
  return api.post('/students/face/register', { studentId, image }, { timeoutMs: options.timeoutMs });
}

export async function deleteFace(studentId: string): Promise<{ message: string }> {
  return api.post('/students/face/delete', { studentId });
}

export interface StudentAccount {
  bound: boolean;
  username?: string;
  studentNumber?: string;
  suggestedUsername?: string;
  lastLogin?: string | null;
  active?: boolean;
}

export const getStudentAccount = (id: string) =>
  api.get<StudentAccount>(`/students/${id}/account`);

export const createStudentAccount = (id: string, password: string) =>
  api.post<{ message: string; username: string }>(`/students/${id}/account`, { password });

export const resetStudentAccountPassword = (id: string, password: string) =>
  api.post<{ message: string }>(`/students/${id}/account/reset-password`, { password });

export const unbindStudentAccount = (id: string) =>
  api.delete<{ message: string }>(`/students/${id}/account`);

export interface StudentAccountRow {
  studentId: string;
  studentNumber: string;
  name: string;
  bound: boolean;
  username: string | null;
  lastLogin: string | null;
  active: boolean | null;
  mustChangePassword: boolean | null;
}

export interface BatchAccountResult {
  created: {
    studentId: string;
    studentNumber: string;
    name: string;
    username: string;
    password: string;
  }[];
  skipped: { studentId: string; name: string; reason: string }[];
}

export const getStudentAccounts = (classroomId: string) =>
  api.get<StudentAccountRow[]>(`/students/accounts?classroomId=${encodeURIComponent(classroomId)}`);

export const batchCreateStudentAccounts = (classroomId: string, studentIds?: string[]) =>
  api.post<BatchAccountResult>('/students/accounts/batch', { classroomId, studentIds });

export const setStudentAccountStatus = (id: string, active: boolean) =>
  api.post<{ message: string; active: boolean }>(`/students/${id}/account/status`, { active });
