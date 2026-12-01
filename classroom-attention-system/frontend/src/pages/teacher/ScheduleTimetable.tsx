/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Button,
  Card,
  DatePicker,
  Divider,
  Empty,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Tag,
  Typography,
  message,
} from 'antd';
import {
  BarChartOutlined,
  CalendarOutlined,
  DeleteOutlined,
  EditOutlined,
  LeftOutlined,
  PlayCircleOutlined,
  PlusOutlined,
  QuestionCircleOutlined,
  RightOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import type { Dayjs } from 'dayjs';
import { useNavigate } from 'react-router-dom';
import { getClassrooms, type Classroom } from '../../services/classroom';
import { listInteractions, type InteractionSummary } from '../../services/interaction';
import {
  createSchedule,
  deleteSchedule,
  listSchedules,
  updateSchedule,
  type ScheduleItem,
  type SchedulePayload,
} from '../../services/schedule';

const { Title, Text } = Typography;

const WEEKDAY_LABELS = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日'];

/** 第 1–12 节的参考时间（仅用于展示） */
const SECTION_TIMES = [
  '08:00-08:45',
  '08:55-09:40',
  '10:00-10:45',
  '10:55-11:40',
  '14:00-14:45',
  '14:55-15:40',
  '16:00-16:45',
  '16:55-17:40',
  '19:00-19:45',
  '19:55-20:40',
  '20:50-21:35',
  '21:45-22:30',
];

const PALETTE = [
  '#f6c445',
  '#4a9bf5',
  '#8b5cf6',
  '#34a853',
  '#ef6c4d',
  '#0ea5a4',
  '#d9468f',
  '#6366f1',
];

const colorFor = (name: string) => {
  let hash = 0;
  for (let i = 0; i < name.length; i += 1) {
    hash = (hash * 31 + name.charCodeAt(i)) >>> 0;
  }
  return PALETTE[hash % PALETTE.length];
};

const mondayOf = (value: Dayjs) => {
  const offset = (value.day() + 6) % 7;
  return value.startOf('day').subtract(offset, 'day');
};

const isActiveOn = (item: ScheduleItem, date: Dayjs) => {
  const key = date.format('YYYY-MM-DD');
  if (item.startDate && key < item.startDate) return false;
  if (item.endDate && key > item.endDate) return false;
  return true;
};

interface FormValues {
  courseName: string;
  lecturer?: string;
  location?: string;
  classroomId: string;
  weekday: number;
  sectionStart: number;
  sectionEnd: number;
  startDate: Dayjs;
  endDate?: Dayjs;
}

const sectionOptions = Array.from({ length: 12 }, (_, i) => {
  const value = i + 1;
  return { value, label: `第 ${value} 节（${SECTION_TIMES[i]}）` };
});

const ScheduleTimetable = () => {
  const navigate = useNavigate();
  const [form] = Form.useForm<FormValues>();

  const [weekStart, setWeekStart] = useState<Dayjs>(() => mondayOf(dayjs()));
  const [schedules, setSchedules] = useState<ScheduleItem[]>([]);
  const [classrooms, setClassrooms] = useState<Classroom[]>([]);
  const [interactions, setInteractions] = useState<InteractionSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [formOpen, setFormOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [editing, setEditing] = useState<ScheduleItem | null>(null);
  const [detail, setDetail] = useState<ScheduleItem | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [list, classes, interactionList] = await Promise.all([
        listSchedules(),
        getClassrooms(),
        listInteractions(),
      ]);
      setSchedules(list);
      setClassrooms(classes);
      setInteractions(interactionList);
    } catch (err: any) {
      message.error(err?.error || '加载课表失败');
    } finally {
      setLoading(false);
    }
  }, []);

  const interactionsBySchedule = useMemo(() => {
    const map: Record<string, InteractionSummary[]> = {};
    interactions.forEach((item) => {
      if (!item.scheduleId) return;
      (map[item.scheduleId] = map[item.scheduleId] || []).push(item);
    });
    return map;
  }, [interactions]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const days = useMemo(
    () => Array.from({ length: 7 }, (_, i) => weekStart.add(i, 'day')),
    [weekStart],
  );

  const dateOfWeekday = useCallback(
    (weekday: number) => weekStart.add(weekday - 1, 'day'),
    [weekStart],
  );

  const weekEntries = useMemo(
    () => schedules.filter((item) => isActiveOn(item, dateOfWeekday(item.weekday))),
    [schedules, dateOfWeekday],
  );

  const semesterStart = useMemo(() => {
    const starts = schedules
      .map((s) => s.startDate)
      .filter((d): d is string => Boolean(d))
      .sort();
    return starts.length > 0 ? mondayOf(dayjs(starts[0])) : null;
  }, [schedules]);

  const weekNo = semesterStart ? weekStart.diff(semesterStart, 'week') + 1 : null;

  const openCreate = (weekday?: number, section?: number) => {
    if (classrooms.length === 0) {
      message.warning('请先在「班级管理」创建一个班级，课程需要绑定班级才能查看专注度数据');
      return;
    }
    setEditing(null);
    form.resetFields();
    form.setFieldsValue({
      weekday: weekday ?? 1,
      sectionStart: section ?? 1,
      sectionEnd: section ?? 1,
      classroomId: classrooms[0].id,
      startDate: semesterStart ?? weekStart,
    });
    setFormOpen(true);
  };

  const openEdit = (item: ScheduleItem) => {
    setDetail(null);
    setEditing(item);
    form.resetFields();
    form.setFieldsValue({
      courseName: item.courseName,
      lecturer: item.lecturer,
      location: item.location,
      classroomId: item.classroomId,
      weekday: item.weekday,
      sectionStart: item.sectionStart,
      sectionEnd: item.sectionEnd,
      startDate: item.startDate ? dayjs(item.startDate) : weekStart,
      endDate: item.endDate ? dayjs(item.endDate) : undefined,
    });
    setFormOpen(true);
  };

  const handleSubmit = async () => {
    let values: FormValues;
    try {
      values = await form.validateFields();
    } catch {
      return;
    }

    const payload: SchedulePayload = {
      courseName: values.courseName.trim(),
      lecturer: values.lecturer?.trim() || '',
      location: values.location?.trim() || '',
      classroomId: values.classroomId,
      weekday: values.weekday,
      sectionStart: values.sectionStart,
      sectionEnd: values.sectionEnd,
      startDate: values.startDate.format('YYYY-MM-DD'),
      endDate: values.endDate ? values.endDate.format('YYYY-MM-DD') : null,
    };

    setSaving(true);
    try {
      if (editing) {
        await updateSchedule(editing.id, payload);
        message.success('课程已更新');
      } else {
        await createSchedule(payload);
        message.success('课程已添加');
      }
      setFormOpen(false);
      setEditing(null);
      await loadData();
    } catch (err: any) {
      message.error(err?.error || '保存失败');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (item: ScheduleItem) => {
    try {
      await deleteSchedule(item.id);
      setDetail(null);
      message.success('课程已删除');
      await loadData();
    } catch (err: any) {
      message.error(err?.error || '删除失败');
    }
  };

  const openDetection = (item: ScheduleItem) => {
    const date = dateOfWeekday(item.weekday).format('YYYY-MM-DD');
    setDetail(null);
    navigate(`/schedule/${item.id}/data?date=${date}`);
  };

  const startClass = (item: ScheduleItem) => {
    const date = dateOfWeekday(item.weekday).format('YYYY-MM-DD');
    setDetail(null);
    navigate(
      `/monitor?scheduleId=${item.id}&classroomId=${item.classroomId}` +
      `&courseDate=${date}&courseName=${encodeURIComponent(item.courseName)}`,
    );
  };

  const entryStartingAt = (weekday: number, section: number) =>
    weekEntries.find((item) => item.weekday === weekday && item.sectionStart === section);

  const entryCovering = (weekday: number, section: number) =>
    weekEntries.some(
      (item) => item.weekday === weekday && item.sectionStart < section && section <= item.sectionEnd,
    );

  const renderCard = (item: ScheduleItem, date: Dayjs) => {
    const background = item.color || colorFor(item.courseName);
    return (
      <div
        role="button"
        tabIndex={0}
        onClick={(event) => {
          event.stopPropagation();
          setDetail(item);
        }}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') setDetail(item);
        }}
        style={{
          background,
          color: '#fff',
          borderRadius: 8,
          padding: '6px 8px',
          height: '100%',
          minHeight: 56,
          display: 'flex',
          flexDirection: 'column',
          gap: 2,
          cursor: 'pointer',
          boxShadow: '0 1px 3px rgba(0,0,0,.12)',
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 4 }}>
          <div style={{ fontWeight: 600, fontSize: 13, lineHeight: 1.35 }}>{item.courseName}</div>
          {(interactionsBySchedule[item.id]?.length ?? 0) > 0 && (
            <span
              style={{
                fontSize: 10,
                background: 'rgba(255,255,255,.28)',
                borderRadius: 4,
                padding: '0 4px',
                whiteSpace: 'nowrap',
              }}
            >
              互动
            </span>
          )}
        </div>
        {item.lecturer && <div style={{ fontSize: 11, opacity: 0.92 }}>{item.lecturer}</div>}
        <div style={{ fontSize: 11, opacity: 0.92 }}>{item.classroomName}</div>
        {item.location && <div style={{ fontSize: 10, opacity: 0.8 }}>{item.location}</div>}
        <div style={{ fontSize: 10, opacity: 0.75, marginTop: 'auto' }}>{date.format('MM-DD')}</div>
      </div>
    );
  };

  return (
    <Card loading={loading && schedules.length === 0}>
      <Space
        style={{ width: '100%', justifyContent: 'space-between', flexWrap: 'wrap', marginBottom: 16 }}
      >
        <Space direction="vertical" size={0}>
          <Title level={4} style={{ margin: 0 }}>
            <CalendarOutlined style={{ marginRight: 8 }} />
            我的课表
          </Title>
          <Text type="secondary" style={{ fontSize: 12 }}>
            点击空白格新增课程；点击课程卡片可查看该次课的专注度数据
          </Text>
        </Space>
        <Space wrap>
          <Button icon={<LeftOutlined />} onClick={() => setWeekStart((w) => w.subtract(7, 'day'))} />
          <Button onClick={() => setWeekStart(mondayOf(dayjs()))}>本周</Button>
          <Button icon={<RightOutlined />} onClick={() => setWeekStart((w) => w.add(7, 'day'))} />
          <Text strong>
            {weekStart.format('YYYY-MM-DD')} ~ {weekStart.add(6, 'day').format('MM-DD')}
          </Text>
          {weekNo !== null && <Tag color="blue">第 {weekNo} 周</Tag>}
          <Button type="primary" icon={<PlusOutlined />} onClick={() => openCreate()}>
            新增课程
          </Button>
        </Space>
      </Space>

      {schedules.length === 0 ? (
        <Empty description="还没有课程，点击右上角「新增课程」开始编排课表" />
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table
            style={{
              width: '100%',
              minWidth: 900,
              borderCollapse: 'collapse',
              tableLayout: 'fixed',
            }}
          >
            <colgroup>
              <col style={{ width: 76 }} />
              {days.map((day) => (
                <col key={day.valueOf()} />
              ))}
            </colgroup>
            <thead>
              <tr>
                <th
                  style={{
                    border: '1px solid #f0f0f0',
                    background: '#fafafa',
                    padding: 8,
                    fontSize: 12,
                    color: '#8c8c8c',
                  }}
                >
                  节次
                </th>
                {days.map((day, index) => {
                  const isToday = day.isSame(dayjs(), 'day');
                  return (
                    <th
                      key={day.valueOf()}
                      style={{
                        border: '1px solid #f0f0f0',
                        background: isToday ? '#e6f4ff' : '#fafafa',
                        padding: '8px 4px',
                        fontSize: 13,
                      }}
                    >
                      <div>{day.format('MM-DD')}</div>
                      <div style={{ fontSize: 12, fontWeight: 400, color: '#8c8c8c' }}>
                        {WEEKDAY_LABELS[index + 1]}
                      </div>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {Array.from({ length: 12 }, (_, i) => i + 1).map((section) => (
                <tr key={section}>
                  <td
                    style={{
                      border: '1px solid #f0f0f0',
                      background: '#fafafa',
                      textAlign: 'center',
                      padding: 4,
                    }}
                  >
                    <div style={{ fontWeight: 600, fontSize: 13 }}>{section}</div>
                    <div style={{ fontSize: 10, color: '#8c8c8c' }}>
                      {SECTION_TIMES[section - 1].split('-')[0]}
                    </div>
                  </td>
                  {days.map((_day, index) => {
                    const weekday = index + 1;
                    const starting = entryStartingAt(weekday, section);
                    if (starting) {
                      const rowSpan = starting.sectionEnd - starting.sectionStart + 1;
                      return (
                        <td
                          key={weekday}
                          rowSpan={rowSpan}
                          style={{
                            border: '1px solid #f0f0f0',
                            padding: 4,
                            verticalAlign: 'top',
                            height: 64,
                          }}
                        >
                          {renderCard(starting, dateOfWeekday(weekday))}
                        </td>
                      );
                    }
                    if (entryCovering(weekday, section)) return null;
                    return (
                      <td
                        key={weekday}
                        onClick={() => openCreate(weekday, section)}
                        style={{
                          border: '1px solid #f0f0f0',
                          height: 64,
                          textAlign: 'center',
                          color: '#e0e0e0',
                          cursor: 'pointer',
                        }}
                      >
                        +
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <Modal
        open={formOpen}
        title={editing ? '编辑课程' : '新增课程'}
        onCancel={() => {
          setFormOpen(false);
          setEditing(null);
        }}
        onOk={handleSubmit}
        confirmLoading={saving}
        okText="保存"
        cancelText="取消"
        destroyOnClose
      >
        <Form form={form} layout="vertical" preserve={false}>
          <Form.Item
            name="courseName"
            label="课程名称"
            rules={[{ required: true, message: '请输入课程名称' }]}
          >
            <Input placeholder="如：机器学习" maxLength={100} />
          </Form.Item>
          <Form.Item name="classroomId" label="检测班级" rules={[{ required: true }]} extra="该课程的学生专注度数据取自这个班级">
            <Select
              options={classrooms.map((c) => ({ value: c.id, label: `${c.name}（${c.studentCount} 人）` }))}
            />
          </Form.Item>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item name="weekday" label="星期" rules={[{ required: true }]} style={{ flex: 1 }}>
              <Select
                options={[1, 2, 3, 4, 5, 6, 7].map((v) => ({ value: v, label: WEEKDAY_LABELS[v] }))}
              />
            </Form.Item>
            <Form.Item
              name="sectionStart"
              label="开始节"
              rules={[{ required: true }]}
              style={{ flex: 1 }}
            >
              <Select options={sectionOptions} />
            </Form.Item>
            <Form.Item
              name="sectionEnd"
              label="结束节"
              dependencies={['sectionStart']}
              style={{ flex: 1 }}
              rules={[
                { required: true, message: '请选择结束节' },
                ({ getFieldValue }) => ({
                  validator(_, value) {
                    if (value == null || value >= getFieldValue('sectionStart')) {
                      return Promise.resolve();
                    }
                    return Promise.reject(new Error('结束节不能早于开始节'));
                  },
                }),
              ]}
            >
              <Select options={sectionOptions} />
            </Form.Item>
          </Space>
          <Space size="middle" style={{ display: 'flex' }}>
            <Form.Item
              name="startDate"
              label="生效开始日期"
              rules={[{ required: true, message: '请选择开始日期' }]}
              style={{ flex: 1 }}
            >
              <DatePicker style={{ width: '100%' }} />
            </Form.Item>
            <Form.Item name="endDate" label="生效结束日期（可选）" style={{ flex: 1 }}>
              <DatePicker style={{ width: '100%' }} />
            </Form.Item>
          </Space>
          <Form.Item name="lecturer" label="上课老师">
            <Input placeholder="如：徐鲁辉" maxLength={50} />
          </Form.Item>
          <Form.Item name="location" label="上课地点">
            <Input placeholder="如：雁山理一区1-314机房" maxLength={100} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        open={Boolean(detail)}
        title={detail?.courseName}
        onCancel={() => setDetail(null)}
        footer={[
          <Button key="edit" icon={<EditOutlined />} onClick={() => detail && openEdit(detail)}>
            编辑
          </Button>,
          <Popconfirm
            key="delete"
            title="删除这门课？"
            description="删除后课表与下钻入口都会消失"
            okText="删除"
            cancelText="取消"
            onConfirm={() => detail && handleDelete(detail)}
          >
            <Button danger icon={<DeleteOutlined />}>
              删除
            </Button>
          </Popconfirm>,
          <Button
            key="start"
            type="primary"
            icon={<PlayCircleOutlined />}
            onClick={() => detail && startClass(detail)}
          >
            开始上课
          </Button>,
          <Button
            key="data"
            icon={<BarChartOutlined />}
            onClick={() => detail && openDetection(detail)}
          >
            查看检测数据
          </Button>,
        ]}
      >
        {detail && (
          <Space direction="vertical" size={4} style={{ width: '100%' }}>
            <Text>
              <Text strong>时间：</Text>
              {WEEKDAY_LABELS[detail.weekday]} 第 {detail.sectionStart}
              {detail.sectionEnd > detail.sectionStart ? `–${detail.sectionEnd}` : ''} 节
              （{SECTION_TIMES[detail.sectionStart - 1]}）
            </Text>
            <Text>
              <Text strong>本次日期：</Text>
              {dateOfWeekday(detail.weekday).format('YYYY-MM-DD')}
            </Text>
            <Text>
              <Text strong>检测班级：</Text>
              {detail.classroomName}
            </Text>
            {detail.lecturer && (
              <Text>
                <Text strong>上课老师：</Text>
                {detail.lecturer}
              </Text>
            )}
            {detail.location && (
              <Text>
                <Text strong>上课地点：</Text>
                {detail.location}
              </Text>
            )}
            <Text type="secondary" style={{ fontSize: 12 }}>
              生效期：{detail.startDate || '不限'} ~ {detail.endDate || '长期'}
            </Text>

            <Divider style={{ margin: '10px 0 4px' }} />
            <Space style={{ width: '100%', justifyContent: 'space-between' }} align="center">
              <Text strong>课堂互动</Text>
              <Button
                size="small"
                type="link"
                icon={<QuestionCircleOutlined />}
                onClick={() => {
                  setDetail(null);
                  navigate('/interactions');
                }}
              >
                去创建
              </Button>
            </Space>

            {(interactionsBySchedule[detail.id] ?? []).length === 0 ? (
              <Text type="secondary" style={{ fontSize: 12 }}>
                本节还没有课堂互动；在「课堂互动」里为本课程创建题目后，可直接从课表进入答题。
              </Text>
            ) : (
              <Space direction="vertical" size={8} style={{ width: '100%' }}>
                {(interactionsBySchedule[detail.id] ?? []).map((item) => (
                  <div
                    key={item.id}
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      gap: 8,
                      border: '1px solid #f0f0f0',
                      borderRadius: 6,
                      padding: '6px 8px',
                    }}
                  >
                    <Space size={6} wrap>
                      <Tag color="blue">{item.date ? dayjs(item.date).format('MM-DD') : '未定日期'}</Tag>
                      <Text style={{ fontSize: 13 }}>{item.title}</Text>
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {item.questionCount ?? 0} 题 · {item.participantCount ?? 0} 人参与
                      </Text>
                    </Space>
                    <Button
                      type="primary"
                      size="small"
                      icon={<QuestionCircleOutlined />}
                      onClick={() => navigate(`/interactions/${item.id}`)}
                    >
                      进入答题
                    </Button>
                  </div>
                ))}
              </Space>
            )}
          </Space>
        )}
      </Modal>
    </Card>
  );
};

export default ScheduleTimetable;
