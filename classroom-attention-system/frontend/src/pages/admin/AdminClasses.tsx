import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Button,
  Card,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from 'antd';
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import {
  createAdminClassroom,
  getAdminClassrooms,
  getAdminTeachers,
  type AdminClassroom,
  type AdminTeacher,
} from '../../services/admin';

const AdminClasses = () => {
  const [classrooms, setClassrooms] = useState<AdminClassroom[]>([]);
  const [teachers, setTeachers] = useState<AdminTeacher[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [form] = Form.useForm();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [classList, teacherList] = await Promise.all([
        getAdminClassrooms(),
        getAdminTeachers(),
      ]);
      setClassrooms(classList);
      setTeachers(teacherList);
    } catch (err: any) {
      message.error(err?.error || '加载班级数据失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const teacherOptions = useMemo(
    () => teachers.map((item) => ({
      value: item.id,
      label: `${item.name}（${item.employeeNumber}）`,
    })),
    [teachers],
  );

  const handleCreate = async () => {
    try {
      const values = await form.validateFields();
      setSaving(true);
      await createAdminClassroom({
        name: values.name.trim(),
        teacherId: values.teacherId,
        courseType: values.courseType || '',
        description: values.description || '',
      });
      message.success('班级已创建并分配给教师');
      setModalOpen(false);
      form.resetFields();
      await load();
    } catch (err: any) {
      if (err?.errorFields) return;
      message.error(err?.error || '创建失败');
    } finally {
      setSaving(false);
    }
  };

  const columns = [
    { title: '班级名称', dataIndex: 'name', key: 'name' },
    { title: '类型', dataIndex: 'courseType', key: 'courseType', width: 120, render: (value: string) => value || '—' },
    {
      title: '班主任',
      dataIndex: 'teacherName',
      key: 'teacherName',
      width: 160,
      render: (value: string) => value || <Typography.Text type="secondary">未分配</Typography.Text>,
    },
    { title: '学生数', dataIndex: 'studentCount', key: 'studentCount', width: 100 },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (value: string) => <Tag color={value === 'ended' ? 'default' : 'green'}>{value === 'ended' ? '已结课' : '进行中'}</Tag>,
    },
  ];

  return (
    <Card
      title="班级管理"
      extra={
        <Space>
          <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void load()}>刷新</Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setModalOpen(true)}>新建班级</Button>
        </Space>
      }
    >
      <Table
        rowKey="id"
        size="small"
        loading={loading}
        dataSource={classrooms}
        columns={columns}
        pagination={{ pageSize: 10 }}
      />

      <Modal
        title="新建班级并分配班主任"
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={() => void handleCreate()}
        confirmLoading={saving}
        okText="创建"
        cancelText="取消"
      >
        <Form form={form} layout="vertical">
          <Form.Item name="name" label="班级名称" rules={[{ required: true, message: '请输入班级名称' }]}>
            <Input placeholder="例如 2024 级数据科学 1 班" maxLength={100} />
          </Form.Item>
          <Form.Item name="courseType" label="班级类型">
            <Input placeholder="例如 行政班 / 教学班" maxLength={50} />
          </Form.Item>
          <Form.Item name="teacherId" label="班主任（教师）" rules={[{ required: true, message: '请选择教师' }]}>
            <Select options={teacherOptions} placeholder="选择教师" showSearch optionFilterProp="label" />
          </Form.Item>
          <Form.Item name="description" label="备注">
            <Input.TextArea rows={3} maxLength={500} placeholder="可选" />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  );
};

export default AdminClasses;
