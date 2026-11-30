/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Input,
  Progress,
  Row,
  Select,
  Space,
  Tag,
  Typography,
  message,
} from 'antd';
import {
  ArrowLeftOutlined,
  CheckCircleFilled,
  CheckOutlined,
  CloseOutlined,
  LeftOutlined,
  ReloadOutlined,
  RightOutlined,
  UserSwitchOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { useNavigate, useParams } from 'react-router-dom';
import {
  addInteractionResponse,
  getInteraction,
  type InteractionDetail,
  type InteractionQuestion,
} from '../../services/interaction';

const { Title, Text } = Typography;

const WEEKDAY_LABELS = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日'];

const InteractionRun = () => {
  const navigate = useNavigate();
  const { interactionId = '' } = useParams<{ interactionId: string }>();
  const [detail, setDetail] = useState<InteractionDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [studentId, setStudentId] = useState<string>('');
  const [questionIndex, setQuestionIndex] = useState(0);
  const [blankAnswer, setBlankAnswer] = useState('');
  const [calledIds, setCalledIds] = useState<string[]>([]);
  const [picking, setPicking] = useState(false);

  const loadDetail = useCallback(async () => {
    if (!interactionId) return;
    setLoading(true);
    try {
      const result = await getInteraction(interactionId);
      setDetail(result);
      setStudentId((current) => current || result.students[0]?.id || '');
    } catch (err: any) {
      message.error(err?.error || '加载互动失败');
    } finally {
      setLoading(false);
    }
  }, [interactionId]);

  useEffect(() => {
    void loadDetail();
  }, [loadDetail]);

  const questions = detail?.questions ?? [];
  const students = detail?.students ?? [];
  const currentQuestion: InteractionQuestion | undefined = questions[questionIndex];
  const currentStudent = students.find((item) => item.id === studentId);

  const answeredQuestionIds = useMemo(() => {
    const ids = new Set<string>();
    const pollIds = new Set(questions.filter((question) => question.type === 'poll').map((question) => question.id));
    (detail?.responses ?? []).forEach((response) => {
      if (response.studentId === studentId && !pollIds.has(response.questionId)) {
        ids.add(response.questionId);
      }
    });
    return ids;
  }, [detail, studentId, questions]);

  const submit = async (isCorrect: boolean, answer?: string) => {
    if (!currentQuestion || !studentId) {
      message.warning('请先选择学生');
      return;
    }
    setSubmitting(true);
    try {
      const result = await addInteractionResponse(interactionId, {
        questionId: currentQuestion.id,
        studentId,
        answer,
        isCorrect,
      });
      message.success(
        currentQuestion.type === 'poll'
          ? `已记录投票：${answer}`
          : isCorrect
            ? `回答正确，+${result.score} 分（该生累计 ${result.studentTotal} 分）`
            : '已记为答错（0 分）',
      );
      setBlankAnswer('');
      await loadDetail();
    } catch (err: any) {
      message.error(err?.error || '记录失败');
    } finally {
      setSubmitting(false);
    }
  };

  const handleChoice = (key: string) => {
    if (!currentQuestion) return;
    void submit(key === currentQuestion.correctAnswer, key);
  };

  const handleVote = (key: string) => {
    if (!currentQuestion) return;
    void submit(false, key);
  };

  const pickRandomStudent = () => {
    if (students.length === 0) return;
    const remaining = students.filter((student) => !calledIds.includes(student.id));
    const pool = remaining.length > 0 ? remaining : students;
    const picked = pool[Math.floor(Math.random() * pool.length)];
    setStudentId(picked.id);
    setCalledIds((previous) => (remaining.length > 0 ? [...previous, picked.id] : [picked.id]));
    setPicking(true);
    window.setTimeout(() => setPicking(false), 600);
    message.success(`点名：${picked.name}`);
  };

  const meta = detail?.interaction;

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card loading={loading && !detail}>
        <Space style={{ width: '100%', justifyContent: 'space-between' }} wrap>
          <Space direction="vertical" size={2}>
            <Space>
              <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/interactions')}>
                返回列表
              </Button>
              <Button icon={<ReloadOutlined />} onClick={() => void loadDetail()} loading={loading}>
                刷新
              </Button>
            </Space>
            <Title level={4} style={{ margin: '6px 0 0' }}>
              {meta?.title || '课堂互动'}
            </Title>
            {meta && (
              <Text type="secondary">
                {meta.courseName || '未关联课程'} · {meta.classroomName}
                {meta.weekday ? ` · ${WEEKDAY_LABELS[meta.weekday]} 第 ${meta.sectionStart} 节` : ''}
                {meta.date ? ` · ${dayjs(meta.date).format('YYYY-MM-DD')}` : ''}
                {' · '}共 {questions.length} 题
              </Text>
            )}
          </Space>
        </Space>
      </Card>

      {questions.length === 0 ? (
        <Empty description="该互动没有题目" />
      ) : (
        <Row gutter={16}>
          <Col xs={24} lg={15}>
            <Card
              title={
                <Space>
                  <Select
                    showSearch
                    style={{ width: 240 }}
                    placeholder="选择学生"
                    value={studentId || undefined}
                    onChange={setStudentId}
                    optionFilterProp="label"
                    options={students.map((student) => ({
                      value: student.id,
                      label: `${student.name}（${student.studentNumber}）· ${student.score} 分`,
                    }))}
                  />
                  <Button icon={<UserSwitchOutlined spin={picking} />} onClick={pickRandomStudent}>
                    随机点名
                  </Button>
                  {calledIds.length > 0 && (
                    <Tag>
                      本轮已点 {calledIds.length}/{students.length}
                      {calledIds.length >= students.length ? '（已全部点过，继续将重新开始）' : ''}
                    </Tag>
                  )}
                  {currentStudent && (
                    <Space size={6}>
                      <Tag color="blue">互动分 {currentStudent.score}</Tag>
                      <Tag>答题 {currentStudent.answered}</Tag>
                      <Tag>答对 {currentStudent.correct}</Tag>
                    </Space>
                  )}
                </Space>
              }
              extra={
                <Space>
                  <Button
                    icon={<LeftOutlined />}
                    disabled={questionIndex === 0}
                    onClick={() => setQuestionIndex((index) => Math.max(0, index - 1))}
                  />
                  <Text>
                    {questionIndex + 1} / {questions.length}
                  </Text>
                  <Button
                    icon={<RightOutlined />}
                    disabled={questionIndex >= questions.length - 1}
                    onClick={() => setQuestionIndex((index) => Math.min(questions.length - 1, index + 1))}
                  />
                </Space>
              }
            >
              {currentQuestion && (
                <Space direction="vertical" size={12} style={{ width: '100%' }}>
                  <Space size={8} wrap>
                    <Tag
                      color={
                        currentQuestion.type === 'choice'
                          ? 'geekblue'
                          : currentQuestion.type === 'poll'
                            ? 'gold'
                            : 'purple'
                      }
                    >
                      {currentQuestion.type === 'choice'
                        ? '选择题'
                        : currentQuestion.type === 'poll'
                          ? '投票'
                          : '填空题'}
                    </Tag>
                    {currentQuestion.type === 'poll' ? (
                      <Tag>不计分</Tag>
                    ) : (
                      <>
                        <Tag>分值 {currentQuestion.points}</Tag>
                        <Tag>权重 {currentQuestion.weight}</Tag>
                        <Tag>满分 {round(currentQuestion.points * currentQuestion.weight)}</Tag>
                      </>
                    )}
                    {answeredQuestionIds.has(currentQuestion.id) && <Tag color="green">该生已答</Tag>}
                  </Space>

                  <Title level={5} style={{ margin: 0 }}>
                    第 {currentQuestion.order} 题：{currentQuestion.stem}
                  </Title>

                  {currentQuestion.type === 'poll' ? (
                    <Space direction="vertical" size={10} style={{ width: '100%' }}>
                      {currentQuestion.options.map((option) => {
                        const totalVotes = currentQuestion.votes.reduce((sum, vote) => sum + vote.count, 0);
                        const voteCount = currentQuestion.votes.find((vote) => vote.key === option.key)?.count ?? 0;
                        const percent = totalVotes > 0 ? Math.round((voteCount * 100) / totalVotes) : 0;
                        return (
                          <div key={option.key}>
                            <Space style={{ width: '100%', justifyContent: 'space-between' }}>
                              <Text>
                                <Text strong style={{ marginRight: 6 }}>{option.key}.</Text>
                                {option.text}
                              </Text>
                              <Space size={8}>
                                <Text type="secondary">{voteCount} 票</Text>
                                <Button
                                  size="small"
                                  type="primary"
                                  loading={submitting}
                                  onClick={() => handleVote(option.key)}
                                >
                                  +1 票
                                </Button>
                              </Space>
                            </Space>
                            <Progress percent={percent} showInfo={false} strokeColor="#faad14" size="small" />
                          </div>
                        );
                      })}
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        投票不计对错、不计互动分，仅统计各选项票数；一名学生一票，重复点击会重复计数。
                      </Text>
                    </Space>
                  ) : currentQuestion.type === 'choice' ? (
                    <Space direction="vertical" size={10} style={{ width: '100%' }}>
                      {currentQuestion.options.map((option) => (
                        <Button
                          key={option.key}
                          block
                          size="large"
                          loading={submitting}
                          onClick={() => handleChoice(option.key)}
                          style={{ textAlign: 'left', height: 'auto', padding: '10px 14px' }}
                        >
                          <Text strong style={{ marginRight: 8 }}>
                            {option.key}.
                          </Text>
                          {option.text}
                        </Button>
                      ))}
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        点击学生回答的选项即记录并自动判分（正确答案：{currentQuestion.correctAnswer}）
                      </Text>
                    </Space>
                  ) : (
                    <Space direction="vertical" size={10} style={{ width: '100%' }}>
                      <Input
                        placeholder="学生口头/书面答案，可留空"
                        value={blankAnswer}
                        onChange={(event) => setBlankAnswer(event.target.value)}
                        maxLength={200}
                      />
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        参考答案：{currentQuestion.correctAnswer}
                        {blankAnswer.trim() === currentQuestion.correctAnswer.trim() ? '（与答案一致）' : ''}
                      </Text>
                      <Space>
                        <Button
                          type="primary"
                          icon={<CheckOutlined />}
                          loading={submitting}
                          onClick={() => void submit(true, blankAnswer.trim())}
                        >
                          判定正确
                        </Button>
                        <Button
                          danger
                          icon={<CloseOutlined />}
                          loading={submitting}
                          onClick={() => void submit(false, blankAnswer.trim())}
                        >
                          判定错误
                        </Button>
                      </Space>
                    </Space>
                  )}

                  <Space size={6} wrap>
                    {questions.map((question, index) => (
                      <Button
                        key={question.id}
                        size="small"
                        type={index === questionIndex ? 'primary' : 'default'}
                        onClick={() => setQuestionIndex(index)}
                      >
                        {question.order}
                        {answeredQuestionIds.has(question.id) ? '✓' : ''}
                      </Button>
                    ))}
                  </Space>
                </Space>
              )}
            </Card>
          </Col>

          <Col xs={24} lg={9}>
            <Card title="实时互动分" size="small" style={{ marginBottom: 16 }}>
              <Space direction="vertical" size={6} style={{ width: '100%', maxHeight: 260, overflowY: 'auto' }}>
                {students.map((student, index) => (
                  <Space
                    key={student.id}
                    style={{ width: '100%', justifyContent: 'space-between' }}
                  >
                    <Space size={6}>
                      <Text style={{ width: 22, display: 'inline-block' }}>{index + 1}.</Text>
                      <Text strong={student.id === studentId}>{student.name}</Text>
                    </Space>
                    <Space size={6}>
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {student.answered} 答 / {student.correct} 对
                      </Text>
                      <Tag color={student.score > 0 ? 'green' : 'default'}>{student.score} 分</Tag>
                    </Space>
                  </Space>
                ))}
              </Space>
            </Card>

            <Card title="最近作答" size="small">
              {(detail?.responses ?? []).length === 0 ? (
                <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="还没有作答记录" />
              ) : (
                <Space direction="vertical" size={8} style={{ width: '100%', maxHeight: 280, overflowY: 'auto' }}>
                  {(detail?.responses ?? []).slice(0, 20).map((response) => (
                    <Row key={response.id} justify="space-between" align="middle">
                      <Col>
                        <Text style={{ fontSize: 13 }}>
                          {response.studentName} · 第 {response.questionOrder} 题
                        </Text>
                        <Text type="secondary" style={{ fontSize: 12, display: 'block' }}>
                          {response.stem.slice(0, 28)}
                        </Text>
                      </Col>
                      <Col>
                        {response.isCorrect ? (
                          <Tag color="green" icon={<CheckCircleFilled />}>+{response.score}</Tag>
                        ) : (
                          <Tag color="red">错</Tag>
                        )}
                      </Col>
                    </Row>
                  ))}
                </Space>
              )}
            </Card>
          </Col>
        </Row>
      )}

      {detail?.interaction && (
        <Alert
          type="info"
          showIcon
          message="互动分不计入专注度"
          description="课堂回答只累计课堂表现互动分，不会写入专注度数据；可在「我的课表 → 课程数据 → 学生画像」中回看每个学生的互动记录。"
        />
      )}
    </Space>
  );
};

const round = (value: number) => Math.round(value * 100) / 100;

export default InteractionRun;
