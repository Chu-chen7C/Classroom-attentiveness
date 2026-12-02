import { api } from './api';

export interface AdminTeacherClassroom {
  id: string;
  name: string;
}

export interface AdminTeacher {
  id: string;
  username: string;
  name: string;
  employeeNumber: string;
  position: string;
  age: number | null;
  active: boolean;
  mustChangePassword: boolean;
  lastLogin: string | null;
  classrooms: AdminTeacherClassroom[];
}

export interface AdminClassroom {
  id: string;
  name: string;
  courseType: string;
  studentCount: number;
  status: string;
  teacherId: string | null;
  teacherName: string;
}

export interface AdminStats {
  teachers: number;
  classrooms: number;
  students: number;
}

export interface TeacherPayload {
  employeeNumber: string;
  name: string;
  position?: string;
  age?: number | null;
  password?: string;
  classroomIds?: string[];
}

export const getAdminStats = () => api.get<AdminStats>('/admin/stats');

export const getAdminTeachers = () => api.get<AdminTeacher[]>('/admin/teachers');

export const createAdminTeacher = (data: TeacherPayload) =>
  api.post<{ message: string; teacher: AdminTeacher }>('/admin/teachers', data);

export const updateAdminTeacher = (id: string, data: TeacherPayload) =>
  api.put<{ message: string; teacher: AdminTeacher }>(`/admin/teachers/${id}`, data);

export const resetAdminTeacherPassword = (id: string, password: string) =>
  api.post<{ message: string }>(`/admin/teachers/${id}/password`, { password });

export const setAdminTeacherStatus = (id: string, active: boolean) =>
  api.post<{ message: string; active: boolean }>(`/admin/teachers/${id}/status`, { active });

export const assignAdminTeacherClassrooms = (id: string, classroomIds: string[]) =>
  api.post<{ message: string; classrooms: AdminTeacherClassroom[] }>(
    `/admin/teachers/${id}/classrooms`,
    { classroomIds },
  );

export const getAdminClassrooms = () => api.get<AdminClassroom[]>('/admin/classrooms');

export const createAdminClassroom = (data: {
  name: string;
  teacherId: string;
  courseType?: string;
  description?: string;
}) => api.post<{ message: string; classroomId: string }>('/admin/classrooms', data);

export interface ImpersonationResult {
  message: string;
  user: { id: string; username: string; realName: string; role: string };
}

export const impersonateTeacher = (id: string) =>
  api.post<ImpersonationResult>(`/admin/teachers/${id}/impersonate`);

export const exitImpersonation = () =>
  api.post<ImpersonationResult>('/admin/exit-impersonation');
