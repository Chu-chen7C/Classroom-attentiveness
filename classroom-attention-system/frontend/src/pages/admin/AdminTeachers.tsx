import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Button,
  Card,
  Col,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  message,
} from 'antd';
import { PlusOutlined, ReloadOutlined, TeamOutlined, UserOutlined } from '@ant-design/icons';
import {
  assignAdminTeacherClassrooms,
  createAdminTeacher,
  getAdminClassrooms,
  getAdminStats,
  getAdminTeachers,
  impersonateTeacher,
  resetAdminTeacherPassword,
  setAdminTeacherStatus,
  updateAdminTeacher,
  type AdminClassroom,
  type AdminStats,
  type AdminTeacher,
} from '../../services/admin';

const AdminTeachers = () => {
  const [teachers, setTeachers] = useState<AdminTeacher[]>([]);
  const [classrooms, setClassrooms] = useState<AdminClassroom[]>([]);
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [loading, setLoading] = useState(false);

  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<AdminTeacher | null>(null);
  const [saving, setSaving] = useState(false);
  const [form] = Form.useForm();

  const [resetTarget, setResetTarget] = useState<AdminTeacher | null>(null);
  const [resetPassword, setResetPassword] = useState('');
  const [resetLoading, setResetLoading] = useState(false);

  const [assignTarget, setAssignTarget] = useState<AdminTeacher | null>(null);
  const [assignIds, setAssignIds] = useState<string[]>([]);
  const [assignSaving, setAssignSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [teacherList, classroomList, statData] = await Promise.all([
        getAdminTeachers(),
        getAdminClassrooms(),
        getAdminStats(),
      ]);
      setTeachers(teacherList);
      setClassrooms(classroomList);
      setStats(statData);
    } catch (err: any) {
      message.error(err?.error || '加载教师数据失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    setModalOpen(true);
  };

  const openEdit = (teacher: AdminTeacher) => {
    setEditing(teacher);
    form.setFieldsValue({
      employeeNumber: teacher.employeeNumber,
      name: teacher.name,
      position: teacher.position,
      age: teacher.age,
      classroomIds: teacher.classrooms.map((item) => item.id),
    });
    setModalOpen(true);
  };

  const handleSave = async () => {
    try {
      const values = await form.validateFields();
      setSaving(true);
      const payload = {
        employeeNumber: values.employeeNumber.trim(),
        name: values.name.trim(),
        position: values.position || '',
        age: values.age ?? null,
        classroomIds: values.classroomIds || [],
      };
      if (editing) {
        await updateAdminTeacher(editing.id, payload);
        message.success('教师信息已更新');
      } else {
        await createAdminTeacher({ ...payload, password: values.password });
        message.success('教师账号已创建，初始密码需告知教师');
      }
      setModalOpen(false);
      await load();
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.error || '保存失败');
    } finally {
      setSaving(false);
    }
  };

  const handleToggleStatus = async (teacher: AdminTeacher) => {
    try {
      await setAdminTeacherStatus(teacher.id, !teacher.active);
      message.success(teacher.active ? '已停用该教师' : '已启用该教师');
      await load();
    } catch (err: any) {
      message.error(err?.error || '操作失败');
    }
  };

  const handleResetPassword = async () => {
    if (!resetTarget) return;
    if (resetPassword.length < 8) {
      message.warning('新密码至少 8 位');
      return;
    }
    setResetLoading(true);
    try {
      await resetAdminTeacherPassword(resetTarget.id, resetPassword);
      message.success('密码已重置，教师首次登录需修改');
      setResetTarget(null);
      setResetPassword('');
    } catch (err: any) {
      message.error(err?.error || '重置失败');
    } finally {
      setResetLoading(false);
    }
  };

  const handleAssign = async () => {
    if (!assignTarget) return;
    setAssignSaving(true);
    try {
      await assignAdminTeacherClassrooms(assignTarget.id, assignIds);
      message.success('行政班级已更新');
      setAssignTarget(null);
      setAssignIds([]);
      await load();
    } catch (err: any) {
      message.error(err?.error || '分配失败');
    } finally {
      setAssignSaving(false);
    }
  };

  const handleViewAsTeacher = async (teacher: AdminTeacher) => {
    localStorage.setItem('adminViewTeacher', teacher.name);
    try {
      await impersonateTeacher(teacher.id);
      window.location.assign('/dashboard');
    } catch (err: any) {
      localStorage.removeItem('adminViewTeacher');
      message.error(err?.error || '切换教师视图失败');
    }
  };

  const classroomOptions = useMemo(
    () => classrooms.map((item) => ({
      value: item.id,
      label: `${item.name}${item.teacherName ? `（当前：${item.teacherName}）` : ''}`,
    })),
    [classrooms],
  );

  const columns = [
    { title: '工号', dataIndex: 'employeeNumber', key: 'employeeNumber', width: 120 },
    { title: '姓名', dataIndex: 'name', key: 'name', width: 110 },
    { title: '职位', dataIndex: 'position', key: 'position', width: 110, render: (value: string) => value || '—' },
    { title: '年龄', dataIndex: 'age', key: 'age', width: 80, render: (value: number | null) => value ?? '—' },
    {
      title: '行政班级',
      key: 'classrooms',
      render: (_: unknown, record: AdminTeacher) => (
        record.classrooms.length === 0
          ? <Typography.Text type="secondary">未分配</Typography.Text>
          : <Space wrap size={4}>{record.classrooms.map((item) => <Tag key={item.id} color="blue">{item.name}</Tag>)}</Space>
      ),
    },
    {
      title: '状态',
      dataIndex: 'active',
      key: 'active',
      width: 90,
      render: (active: boolean) => <Tag color={active ? 'green' : 'red'}>{active ? '启用' : '停用'}</Tag>,
    },
    {
      title: '操作',
      key: 'action',
      width: 320,
      render: (_: unknown, record: AdminTeacher) => (
        <Space wrap size={6}>
          <Button size="small" type="primary" ghost onClick={() => void handleViewAsTeacher(record)}>
            查看数据
          </Button>
          <Button size="small" onClick={() => openEdit(record)}>编辑</Button>
          <Button size="small" onClick={() => {
            setAssignTarget(record);
            setAssignIds(record.classrooms.map((item) => item.id));
          }}>分配班级</Button>
          <Button size="small" onClick={() => { setResetTarget(record); setResetPassword(''); }}>重置密码</Button>
          <Popconfirm
            title={record.active ? '停用后该教师将无法登录，确认？' : '确认启用该教师？'}
            okText="确认"
            cancelText="取消"
            onConfirm={() => void handleToggleStatus(record)}
          >
            <Button size="small" danger={record.active}>{record.active ? '停用' : '启用'}</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <div>
      <Row gutter={16} style={{ marginBottom: 16 }}>
        <Col xs={8}>
          <Card><Statistic title="教师总数" value={stats?.teachers ?? teachers.length} prefix={<TeamOutlined />} /></Card>
        </Col>
        <Col xs={8}>
          <Card><Statistic title="班级总数" value={stats?.classrooms ?? classrooms.length} /></Card>
        </Col>
        <Col xs={8}>
          <Card><Statistic title="学生总数" value={stats?.students ?? 0} prefix={<UserOutlined />} /></Card>
        </Col>
      </Row>

      <Card
        title="教师账号管理"
        extra={
          <Space>
            <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void load()}>刷新</Button>
            <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>新建教师</Button>
          </Space>
        }
      >
        <Table
          rowKey="id"
          size="small"
          loading={loading}
          dataSource={teachers}
          columns={columns}
          pagination={{ pageSize: 10 }}
        />
      </Card>

      <Modal
        title={editing ? `编辑教师：${editing.name}` : '新建教师账号'}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={() => void handleSave()}
        confirmLoading={saving}
        okText="保存"
        cancelText="取消"
        width={560}
      >
        <Form form={form} layout="vertical">
          <Form.Item
            name="employeeNumber"
            label="教师工号（同时作为登录账号）"
            rules={[{ required: true, message: '请输入教师工号' }]}
          >
            <Input placeholder="例如 20240001" maxLength={50} />
          </Form.Item>
          <Form.Item name="name" label="姓名" rules={[{ required: true, message: '请输入姓名' }]}>
            <Input placeholder="教师姓名" maxLength={50} />
          </Form.Item>
          <Form.Item name="position" label="职位">
            <Input placeholder="例如 讲师 / 副教授 / 班主任" maxLength={50} />
          </Form.Item>
          <Form.Item name="age" label="年龄">
            <InputNumber min={18} max={100} style={{ width: '100%' }} placeholder="18-100" />
          </Form.Item>
          {!editing && (
            <Form.Item
              name="password"
              label="初始密码"
              rules={[
                { required: true, message: '请输入初始密码' },
                { min: 8, message: '至少 8 位' },
              ]}
            >
              <Input.Password placeholder="至少 8 位，教师首次登录需修改" />
            </Form.Item>
          )}
          <Form.Item name="classroomIds" label="行政班级（可多选）">
            <Select mode="multiple" options={classroomOptions} placeholder="选择该教师负责的班级" />
          </Form.Item>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            注意：班级被分配给新教师后，会从原教师名下转出。
          </Typography.Text>
        </Form>
      </Modal>

      <Modal
        title={assignTarget ? `分配「${assignTarget.name}」的行政班级` : '分配行政班级'}
        open={Boolean(assignTarget)}
        onCancel={() => { setAssignTarget(null); setAssignIds([]); }}
        onOk={() => void handleAssign()}
        confirmLoading={assignSaving}
        okText="保存"
        cancelText="取消"
      >
        <Select
          mode="multiple"
          style={{ width: '100%' }}
          options={classroomOptions}
          value={assignIds}
          onChange={setAssignIds}
          placeholder="选择该教师负责的班级"
        />
        <Typography.Text type="secondary" style={{ fontSize: 12, display: 'block', marginTop: 8 }}>
          已归属其他教师的班级会转给当前教师。
        </Typography.Text>
      </Modal>

      <Modal
        title={resetTarget ? `重置「${resetTarget.name}」的密码` : '重置密码'}
        open={Boolean(resetTarget)}
        onCancel={() => { setResetTarget(null); setResetPassword(''); }}
        onOk={() => void handleResetPassword()}
        confirmLoading={resetLoading}
        okText="重置"
        cancelText="取消"
      >
        <Input.Password
          placeholder="新密码（至少 8 位）"
          value={resetPassword}
          onChange={(event) => setResetPassword(event.target.value)}
        />
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          重置后教师首次登录会提示修改密码。
        </Typography.Text>
      </Modal>
    </div>
  );
};

export default AdminTeachers;
