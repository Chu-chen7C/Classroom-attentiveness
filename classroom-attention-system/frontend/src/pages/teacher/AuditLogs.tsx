import { useCallback, useEffect, useState } from 'react';
import { Button, Card, Space, Table, Tag, Typography, message } from 'antd';
import { ReloadOutlined, SafetyCertificateOutlined } from '@ant-design/icons';
import { ACTION_LABELS, getAuditLogs, type AuditLog } from '../../services/audit';

const ACTION_COLORS: Record<string, string> = {
  'student.account.create': 'blue',
  'student.account.batch_create': 'blue',
  'student.account.reset_password': 'gold',
  'student.account.enable': 'green',
  'student.account.disable': 'orange',
  'student.account.unbind': 'red',
  'consent.grant': 'green',
  'password.change': 'purple',
  'report.export': 'cyan',
};

const AuditLogs = () => {
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setLogs(await getAuditLogs(100));
    } catch (err: any) {
      message.error(err?.error || '加载审计日志失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const columns = [
    {
      title: '时间',
      dataIndex: 'createdAt',
      key: 'createdAt',
      width: 180,
      render: (value: string | null) => value?.replace('T', ' ') || '—',
    },
    {
      title: '操作',
      dataIndex: 'action',
      key: 'action',
      width: 200,
      render: (value: string) => (
        <Tag color={ACTION_COLORS[value] || 'default'}>
          {ACTION_LABELS[value] || value}
        </Tag>
      ),
    },
    {
      title: '操作者',
      dataIndex: 'actorRole',
      key: 'actorRole',
      width: 100,
      render: (value: string | null) => (value === 'student' ? '学生' : value === 'teacher' ? '教师' : '系统'),
    },
    {
      title: '对象',
      key: 'target',
      width: 180,
      render: (_: unknown, record: AuditLog) =>
        record.targetType ? `${record.targetType}#${record.targetId || ''}` : '—',
    },
    {
      title: '详情',
      dataIndex: 'detail',
      key: 'detail',
      render: (value: string | null) => value || '—',
    },
    {
      title: 'IP',
      dataIndex: 'ip',
      key: 'ip',
      width: 130,
      render: (value: string | null) => value || '—',
    },
  ];

  return (
    <div>
      <Card
        title={
          <Space>
            <SafetyCertificateOutlined />
            安全审计
          </Space>
        }
        extra={
          <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void load()}>
            刷新
          </Button>
        }
      >
        <Typography.Paragraph type="secondary">
          记录账号开通、密码重置、学生确认摄像头数据使用、报告导出等敏感操作，仅展示与当前教师相关的记录。
        </Typography.Paragraph>
        <Table
          rowKey="id"
          size="small"
          dataSource={logs}
          columns={columns}
          pagination={{ pageSize: 20 }}
        />
      </Card>
    </div>
  );
};

export default AuditLogs;
