/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useState } from 'react';
import {
  Button,
  Card,
  Col,
  DatePicker,
  Divider,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Row,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { DeleteOutlined, PlayCircleOutlined, PlusOutlined, ReloadOutlined } from '@ant-design/icons';
import dayjs from 'dayjs';
import type { Dayjs } from 'dayjs';
import { useNavigate } from 'react-router-dom';
import { listSchedules, type ScheduleItem } from '../../services/schedule';
import {
  createInteraction,
  deleteInteraction,
  listInteractions,
  type InteractionSummary,
  type QuestionPayload,
  type QuestionType,
} from '../../services/interaction';

const { Title, Text } = Typography;

const WEEKDAY_LABELS = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日'];
const OPTION_KEYS = ['A', 'B', 'C', 'D'];

interface QuestionFormValues {
  type: QuestionType;
  stem: string;
  optionA?: string;
  optionB?: string;
  optionC?: string;
  optionD?: string;
  correctKey?: string;
  blankAnswer?: string;
  points: number;
  weight: number;
}

interface FormValues {
  scheduleId: string;
  title: string;
  date: Dayjs;
  questions: QuestionFormValues[];
}

const collectOptions = (question: QuestionFormValues): string[] => {
  const raw = [question.optionA, question.optionB, question.optionC, question.optionD];
  const options: string[] = [];
  for (const item of raw) {
    const text = (item || '').trim();
    if (!text) break;
    options.push(text);
  }
  return options;
};

const InteractionList = () => {
  const navigate = useNavigate();
  const [form] = Form.useForm<FormValues>();
  const [interactions, setInteractions] = useState<InteractionSummary[]>([]);
  const [schedules, setSchedules] = useState<ScheduleItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [list, scheduleList] = await Promise.all([listInteractions(), listSchedules()]);
      setInteractions(list);
      setSchedules(scheduleList);
    } catch (err: any) {
      message.error(err?.error || '加载课堂互动失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const openCreate = () => {
    if (schedules.length === 0) {
      message.warning('请先在「我的课表」中创建课程，互动需要关联一节课');
      return;
    }
    form.resetFields();
    form.setFieldsValue({
      scheduleId: schedules[0].id,
      title: schedules[0].courseName,
      date: dayjs(),
      questions: [
        { type: 'choice', stem: '', points: 2, weight: 1 },
      ],
    });
    setModalOpen(true);
  };

  const handleSubmit = async () => {
    let values: FormValues;
    try {
      values = await form.validateFields();
    } catch {
      return;
    }

    const questions: QuestionPayload[] = [];
    for (let index = 0; index < values.questions.length; index += 1) {
      const question = values.questions[index];
      const label = `第 ${index + 1} 题`;
      if (!question.stem?.trim()) {
        message.error(`${label}：请填写题干`);
        return;
      }
      if (question.type === 'poll') {
        const options = collectOptions(question);
        if (options.length < 2) {
          message.error(`${label}：投票题至少填写 A、B 两个选项，且需按 A→D 顺序填写`);
          return;
        }
        questions.push({
          type: 'poll',
          stem: question.stem.trim(),
          options,
          correctAnswer: '',
          points: 1,
          weight: 1,
        });
        continue;
      }
      if (question.type === 'choice') {
        const options = collectOptions(question);
        if (options.length < 2) {
          message.error(`${label}：选择题至少填写 A、B 两个选项，且需按 A→D 顺序填写`);
          return;
        }
        const keyIndex = OPTION_KEYS.indexOf(question.correctKey || '');
        if (keyIndex < 0 || keyIndex >= options.length) {
          message.error(`${label}：请选择正确答案（${OPTION_KEYS.slice(0, options.length).join('/')}）`);
          return;
        }
        questions.push({
          type: 'choice',
          stem: question.stem.trim(),
          options,
          correctAnswer: question.correctKey as string,
          points: Number(question.points ?? 2),
          weight: Number(question.weight ?? 1),
        });
      } else {
        if (!question.blankAnswer?.trim()) {
          message.error(`${label}：填空题请填写参考答案`);
          return;
        }
        questions.push({
          type: 'blank',
          stem: question.stem.trim(),
          correctAnswer: question.blankAnswer.trim(),
          points: Number(question.points ?? 2),
          weight: Number(question.weight ?? 1),
        });
      }
    }

    setSaving(true);
    try {
      const result = await createInteraction({
        scheduleId: values.scheduleId,
        title: values.title?.trim() || '课堂互动',
        date: values.date ? values.date.format('YYYY-MM-DD') : undefined,
        questions,
      });
      message.success('互动已创建');
      setModalOpen(false);
      await loadData();
      navigate(`/interactions/${result.interaction.id}`);
    } catch (err: any) {
      message.error(err?.error || '创建失败');
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await deleteInteraction(id);
      message.success('已删除');
      await loadData();
    } catch (err: any) {
      message.error(err?.error || '删除失败');
    }
  };

  const columns: ColumnsType<InteractionSummary> = [
    {
      title: '互动标题',
      dataIndex: 'title',
      render: (value: string, row) => (
        <Space direction="vertical" size={0}>
          <Text strong>{value}</Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {row.courseName || '未关联课程'} · {row.classroomName}
          </Text>
        </Space>
      ),
    },
    {
      title: '日期',
      dataIndex: 'date',
      width: 120,
      render: (value: string | null) => (value ? dayjs(value).format('YYYY-MM-DD') : '—'),
    },
    {
      title: '题目',
      dataIndex: 'questionCount',
      width: 80,
      align: 'center',
      render: (value: number | undefined) => <Tag>{value ?? 0} 题</Tag>,
    },
    {
      title: '参与',
      dataIndex: 'participantCount',
      width: 110,
      align: 'center',
      render: (value: number | undefined, row) => (
        <Text>
          {value ?? 0} 人 / {row.responseCount ?? 0} 次
        </Text>
      ),
    },
    {
      title: '累计互动分',
      dataIndex: 'totalScore',
      width: 110,
      align: 'right',
      render: (value: number | undefined) => <Text strong>{Number(value ?? 0).toFixed(1)}</Text>,
    },
    {
      title: '操作',
      width: 170,
      render: (_, row) => (
        <Space>
          <Button
            type="primary"
            size="small"
            icon={<PlayCircleOutlined />}
            onClick={() => navigate(`/interactions/${row.id}`)}
          >
            进入
          </Button>
          <Popconfirm
            title="删除这个互动？"
            description="题目与作答记录将一并删除"
            okText="删除"
            cancelText="取消"
            onConfirm={() => handleDelete(row.id)}
          >
            <Tooltip title="删除互动">
              <Button danger size="small" icon={<DeleteOutlined />} />
            </Tooltip>
          </Popconfirm>
        </Space>
      ),
    },
  ];

  return (
    <Card>
      <Space style={{ width: '100%', justifyContent: 'space-between', marginBottom: 16 }} wrap>
        <Space direction="vertical" size={0}>
          <Title level={4} style={{ margin: 0 }}>
            课堂互动
          </Title>
          <Text type="secondary" style={{ fontSize: 12 }}>
            课堂问答不计入专注度，单独累计「互动分」；可按课表课程创建，进入后点名作答
          </Text>
        </Space>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={() => void loadData()} loading={loading}>
            刷新
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            新建互动
          </Button>
        </Space>
      </Space>

      {interactions.length === 0 && !loading ? (
        <Empty description="还没有课堂互动，点击「新建互动」创建" />
      ) : (
        <Table<InteractionSummary>
          rowKey="id"
          dataSource={interactions}
          columns={columns}
          loading={loading}
          pagination={false}
        />
      )}

      <Modal
        open={modalOpen}
        title="新建课堂互动"
        width={760}
        onCancel={() => setModalOpen(false)}
        onOk={handleSubmit}
        confirmLoading={saving}
        okText="创建并进入"
        cancelText="取消"
        destroyOnClose
      >
        <Form form={form} layout="vertical" preserve={false}>
          <Row gutter={12}>
            <Col xs={24} md={12}>
              <Form.Item name="scheduleId" label="关联课表课程" rules={[{ required: true }]}>
                <Select
                  options={schedules.map((item) => ({
                    value: item.id,
                    label: `${item.courseName} · ${WEEKDAY_LABELS[item.weekday]} 第 ${item.sectionStart}${
                      item.sectionEnd > item.sectionStart ? `–${item.sectionEnd}` : ''
                    } 节 · ${item.classroomName}`,
                  }))}
                  onChange={(value) => {
                    const target = schedules.find((item) => item.id === value);
                    if (target) form.setFieldValue('title', target.courseName);
                  }}
                />
              </Form.Item>
            </Col>
            <Col xs={24} sm={7}>
              <Form.Item name="title" label="互动标题" rules={[{ required: true, message: '请填写标题' }]}>
                <Input maxLength={100} />
              </Form.Item>
            </Col>
            <Col xs={12} sm={5}>
              <Form.Item name="date" label="日期" rules={[{ required: true }]}>
                <DatePicker style={{ width: '100%' }} />
              </Form.Item>
            </Col>
          </Row>

          <Divider orientation="left" style={{ margin: '4px 0 12px' }}>
            题目
          </Divider>

          <Form.List name="questions">
            {(fields, { add, remove }) => (
              <Space direction="vertical" size={12} style={{ width: '100%' }}>
                {fields.map((field, index) => (
                  <Card
                    key={field.key}
                    size="small"
                    title={`第 ${index + 1} 题`}
                    extra={
                      fields.length > 1 ? (
                        <Button type="link" danger size="small" onClick={() => remove(field.name)}>
                          删除
                        </Button>
                      ) : null
                    }
                  >
                    <Row gutter={12}>
                      <Col xs={12} md={6}>
                        <Form.Item
                          name={[field.name, 'type']}
                          label="题型"
                          rules={[{ required: true }]}
                          initialValue="choice"
                        >
                          <Select
                            options={[
                              { value: 'choice', label: '选择题' },
                              { value: 'blank', label: '填空题' },
                              { value: 'poll', label: '投票（不计分）' },
                            ]}
                          />
                        </Form.Item>
                      </Col>
                      <Col xs={24} md={10}>
                        <Form.Item
                          name={[field.name, 'stem']}
                          label="题干"
                          rules={[{ required: true, message: '请填写题干' }]}
                        >
                          <Input placeholder="如：下列哪个是操作系统？" maxLength={500} />
                        </Form.Item>
                      </Col>
                      <Col xs={12} sm={6} md={4}>
                        <Form.Item name={[field.name, 'points']} label="分值" initialValue={2}>
                          <InputNumber min={0.5} max={20} step={0.5} style={{ width: '100%' }} />
                        </Form.Item>
                      </Col>
                      <Col xs={12} sm={6} md={4}>
                        <Form.Item name={[field.name, 'weight']} label="权重" initialValue={1}>
                          <InputNumber min={0.1} max={5} step={0.1} style={{ width: '100%' }} />
                        </Form.Item>
                      </Col>
                    </Row>

                    <Form.Item noStyle shouldUpdate>
                      {() => {
                        const type = form.getFieldValue(['questions', field.name, 'type']) || 'choice';
                        if (type === 'blank') {
                          return (
                            <Form.Item
                              name={[field.name, 'blankAnswer']}
                              label="参考答案"
                              rules={[{ required: true, message: '请填写参考答案' }]}
                            >
                              <Input placeholder="如：北京" maxLength={200} />
                            </Form.Item>
                          );
                        }

                        const optionInputs = (
                          <Row gutter={8}>
                            {OPTION_KEYS.map((key, optionIndex) => (
                              <Col xs={12} md={6} key={key}>
                                <Form.Item
                                  name={[field.name, `option${key}`]}
                                  label={`选项 ${key}`}
                                  rules={[
                                    {
                                      required: optionIndex < 2,
                                      message: '至少填写 A、B 两个选项',
                                    },
                                  ]}
                                >
                                  <Input maxLength={200} placeholder={`选项 ${key}`} />
                                </Form.Item>
                              </Col>
                            ))}
                          </Row>
                        );

                        if (type === 'poll') {
                          return (
                            <>
                              {optionInputs}
                              <Text type="secondary" style={{ fontSize: 12 }}>
                                投票题没有标准答案，学生逐票计入票数，不计互动分。
                              </Text>
                            </>
                          );
                        }

                        return (
                          <>
                            {optionInputs}
                            <Form.Item
                              name={[field.name, 'correctKey']}
                              label="正确答案"
                              rules={[{ required: true, message: '请选择正确答案' }]}
                            >
                              <Select
                                style={{ width: 160 }}
                                options={OPTION_KEYS.map((key) => ({ value: key, label: key }))}
                              />
                            </Form.Item>
                          </>
                        );
                      }}
                    </Form.Item>
                  </Card>
                ))}
                <Button
                  type="dashed"
                  icon={<PlusOutlined />}
                  onClick={() => add({ type: 'choice', points: 2, weight: 1 })}
                  block
                >
                  添加题目
                </Button>
              </Space>
            )}
          </Form.List>
        </Form>
      </Modal>
    </Card>
  );
};

export default InteractionList;
