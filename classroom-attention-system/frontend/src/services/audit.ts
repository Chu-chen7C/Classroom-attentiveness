import { api } from './api';

export interface AuditLog {
  id: number;
  action: string;
  actorRole: string | null;
  targetType: string | null;
  targetId: string | null;
  detail: string | null;
  ip: string | null;
  createdAt: string | null;
}

export const getAuditLogs = (limit = 100) =>
  api.get<AuditLog[]>(`/audit?limit=${limit}`);

export const ACTION_LABELS: Record<string, string> = {
  'student.account.create': '开通学生账号',
  'student.account.batch_create': '批量开通学生账号',
  'student.account.reset_password': '重置学生密码',
  'student.account.enable': '启用学生账号',
  'student.account.disable': '停用学生账号',
  'student.account.unbind': '解绑学生账号',
  'consent.grant': '学生确认摄像头数据使用',
  'password.change': '修改密码',
  'report.export': '导出课后报告',
};
