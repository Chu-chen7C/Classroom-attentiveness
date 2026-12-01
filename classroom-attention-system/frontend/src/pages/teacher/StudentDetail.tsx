/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Progress,
  Row,
  Space,
  Statistic,
  Tag,
  Typography,
  message,
} from 'antd';
import {
  ArrowLeftOutlined,
  BulbOutlined,
  ReloadOutlined,
  RiseOutlined,
  FallOutlined,
} from '@ant-design/icons';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from 'recharts';
import dayjs from 'dayjs';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { getStudentDetail, type StudentDetailResponse, type StudentSeriesPoint } from '../../services/schedule';
import { getStudentInteractions, type StudentInteractionHistory } from '../../services/interaction';
import { useAttentionScoring } from '../../hooks/useAttentionScoring';

const { Title, Text } = Typography;

const WEEKDAY_LABELS = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日'];

const LEVEL_META: Record<string, { label: string; color: string }> = {
  high: { label: '高专注', color: 'green' },
  medium: { label: '中等', color: 'orange' },
  low: { label: '偏低', color: 'red' },
  none: { label: '无数据', color: 'default' },
};

const stateColor = (state: string) => {
  if (!state) return '#f0f0f0';
  if (/(正视|抬头)/.test(state)) return '#52c41a';
  if (/(左看|右看|侧身|转头)/.test(state)) return '#faad14';
  if (/(低头|闭眼|趴桌)/.test(state)) return '#f5222d';
  return '#bfbfbf';
};

const levelColor = (level: StudentSeriesPoint['level']) => {
  if (level === 'high') return '#52c41a';
  if (level === 'medium') return '#faad14';
  if (level === 'low') return '#f5222d';
  return '#d9d9d9';
};

const StudentDetail = () => {
  const navigate = useNavigate();
  const { scheduleId = '', studentId = '' } = useParams<{ scheduleId: string; studentId: string }>();
  const [searchParams] = useSearchParams();
  const date = searchParams.get('date') || '';
  const { highMin, mediumMin } = useAttentionScoring();

  const [data, setData] = useState<StudentDetailResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [interactions, setInteractions] = useState<StudentInteractionHistory | null>(null);

  useEffect(() => {
    if (!studentId) return;
    let cancelled = false;
    getStudentInteractions(studentId)
      .then((result) => {
        if (!cancelled) setInteractions(result);
      })
      .catch(() => {
        if (!cancelled) setInteractions(null);
      });
    return () => {
      cancelled = true;
    };
  }, [studentId]);

  const loadData = useCallback(async () => {
    if (!scheduleId || !studentId) return;
    setLoading(true);
    setError(null);
    try {
      setData(await getStudentDetail(scheduleId, studentId, date));
    } catch (err: any) {
      const text = err?.error || '加载学生数据失败';
      setError(text);
      message.error(text);
    } finally {
      setLoading(false);
    }
  }, [scheduleId, studentId, date]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const series = data?.series ?? [];
  const summary = data?.summary;
  const comparison = data?.comparison;
  const schedule = data?.schedule;
  const insight = data?.insight;

  const chartInterval = Math.max(0, Math.floor(series.length / 8));
  const coveredPct = summary ? Math.round(summary.coverageRate * 100) : 0;
  const focusPct = summary && summary.totalMinutes
    ? Math.round((summary.highMinutes * 100) / summary.totalMinutes)
    : 0;

  const lowSegments = data?.lowSegments ?? [];
  const events = data?.events ?? [];

  const trendData = useMemo(
    () => (data?.trend ?? []).map((item) => ({ label: item.label, score: item.avgScore })),
    [data],
  );

  const attentionWindow = lowSegments[0]
    ? `${lowSegments[0].start}–${lowSegments[0].end}`
    : events[0]
      ? `${events[0].start}–${events[0].end}`
      : null;

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      {/* 第一层：结论 */}
      <Card loading={loading && !data}>
        <Space direction="vertical" size={10} style={{ width: '100%' }}>
          <Space wrap>
            <Button
              icon={<ArrowLeftOutlined />}
              onClick={() => navigate(`/schedule/${scheduleId}/data?date=${date}`)}
            >
              返回课程
            </Button>
            <Button icon={<ReloadOutlined />} onClick={() => void loadData()} loading={loading}>
              刷新
            </Button>
          </Space>

          <Space wrap align="baseline" size={12}>
            <Title level={4} style={{ margin: 0 }}>
              {data?.student.name || '学生详情'}
            </Title>
            {data?.student.studentNumber && (
              <Text type="secondary">{data.student.studentNumber}</Text>
            )}
            {summary && <Tag color={LEVEL_META[summary.level].color}>{LEVEL_META[summary.level].label}</Tag>}
            {attentionWindow && <Tag color="volcano">需关注 {attentionWindow}</Tag>}
          </Space>

          {schedule && data && (
            <Text type="secondary">
              {schedule.courseName} · {WEEKDAY_LABELS[schedule.weekday]} 第 {schedule.sectionStart}
              {schedule.sectionEnd > schedule.sectionStart ? `–${schedule.sectionEnd}` : ''} 节（
              {data.window.startTime}–{data.window.endTime}） · {data.window.date} · 班级 {schedule.classroomName}
            </Text>
          )}

          {insight && (
            <Alert
              type={summary?.samples ? 'info' : 'warning'}
              showIcon
              icon={<BulbOutlined />}
              message={insight.headline}
              description={insight.detail}
            />
          )}
        </Space>
      </Card>

      {error && <Alert type="error" showIcon message={error} />}

      {data?.source === 'attention' && (
        <Alert
          type="warning"
          showIcon
          message="本次数据来自 AttentionData（BehaviorDetail 在该时间段无记录），状态构成可能不完整"
        />
      )}

      {summary && summary.samples > 0 && coveredPct < 60 && (
        <Alert
          type="warning"
          showIcon
          message={`该生识别覆盖率仅 ${coveredPct}%，结论仅供参考`}
          description="识别覆盖率低通常意味着座位偏后、遮挡或人脸未录入。未识别时段不会被计入低专注统计。"
        />
      )}

      {/* 第二层：过程（曲线 + 状态带 + 低专注时段） */}
      <Card title="专注过程">
        {series.length === 0 ? (
          <Empty description="暂无可展示的时间数据" />
        ) : (
          <>
            <div style={{ width: '100%', height: 260 }}>
              <ResponsiveContainer>
                <BarChart data={series} margin={{ top: 8, right: 16, left: -8, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="label" interval={chartInterval} fontSize={12} />
                  <YAxis domain={[0, 10]} />
                  <RechartsTooltip
                    formatter={(value) => [
                      value == null ? '未采集' : `${Number(value).toFixed(2)} 分`,
                      '专注度',
                    ]}
                    labelFormatter={(label) => `时间 ${label}`}
                  />
                  <ReferenceLine
                    y={highMin}
                    stroke="#52c41a"
                    strokeDasharray="4 4"
                    label={{ value: '高', position: 'right', fontSize: 11 }}
                  />
                  <ReferenceLine
                    y={mediumMin}
                    stroke="#faad14"
                    strokeDasharray="4 4"
                    label={{ value: '中', position: 'right', fontSize: 11 }}
                  />
                  <Bar dataKey="score" radius={[3, 3, 0, 0]}>
                    {series.map((item) => (
                      <Cell key={item.minute} fill={levelColor(item.level)} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div style={{ marginTop: 10 }}>
              <Text type="secondary" style={{ fontSize: 12 }}>
                状态带（每分钟主导状态，灰色为未采集）
              </Text>
              <div style={{ display: 'flex', gap: 2, marginTop: 6 }}>
                {series.map((item) => (
                  <div
                    key={item.minute}
                    title={`${item.label} ${item.state || '未识别'}${item.score != null ? ` · ${item.score} 分` : ''}`}
                    style={{
                      flex: 1,
                      height: 12,
                      borderRadius: 2,
                      background: item.samples > 0 ? stateColor(item.state) : '#f0f0f0',
                    }}
                  />
                ))}
              </div>
              <Space size={12} style={{ marginTop: 6 }} wrap>
                <Text style={{ fontSize: 12 }}><span style={{ color: '#52c41a' }}>■</span> 正视/抬头</Text>
                <Text style={{ fontSize: 12 }}><span style={{ color: '#faad14' }}>■</span> 转头/侧看</Text>
                <Text style={{ fontSize: 12 }}><span style={{ color: '#f5222d' }}>■</span> 低头/闭眼</Text>
                <Text style={{ fontSize: 12 }}><span style={{ color: '#f0f0f0', border: '1px solid #d9d9d9' }}>■</span> 未采集</Text>
              </Space>
            </div>

            {(lowSegments.length > 0 || events.length > 0) && (
              <div style={{ marginTop: 12 }}>
                <Text strong style={{ fontSize: 13 }}>需要关注的时段</Text>
                <div style={{ marginTop: 6 }}>
                  <Space size={8} wrap>
                    {lowSegments.map((segment) => (
                      <Tag color="volcano" key={`${segment.start}-${segment.end}`}>
                        {segment.start}–{segment.end} · {segment.minutes} 分钟 · 均值 {segment.avgScore ?? '—'}
                      </Tag>
                    ))}
                    {events.map((event) => (
                      <Tag color="red" key={`${event.type}-${event.start}`}>
                        {event.label} {event.start}–{event.end}（{event.minutes} 分钟）
                      </Tag>
                    ))}
                  </Space>
                </div>
              </div>
            )}
          </>
        )}
      </Card>

      {/* 第二层数据卡：时长构成 + 第三层稳定性 */}
      <Row gutter={16}>
        <Col xs={24} md={14}>
          <Card title="专注时长构成">
            <Row gutter={16}>
              <Col xs={12} sm={8}>
                <Statistic title="高专注" value={summary?.highMinutes ?? 0} suffix="分钟" valueStyle={{ color: '#52c41a' }} />
              </Col>
              <Col xs={12} sm={8}>
                <Statistic title="中等" value={summary?.mediumMinutes ?? 0} suffix="分钟" valueStyle={{ color: '#faad14' }} />
              </Col>
              <Col xs={12} sm={8}>
                <Statistic title="偏低" value={summary?.lowMinutes ?? 0} suffix="分钟" valueStyle={{ color: '#f5222d' }} />
              </Col>
            </Row>
            <div style={{ marginTop: 12 }}>
              <Text type="secondary" style={{ fontSize: 12 }}>
                高专注占采集时长 {focusPct}% · 共 {summary?.coveredMinutes ?? 0}/{summary?.totalMinutes ?? 0} 分钟有数据
              </Text>
              <Progress
                percent={focusPct}
                strokeColor="#52c41a"
                trailColor="#f0f0f0"
                showInfo={false}
                style={{ marginTop: 4 }}
              />
            </div>
          </Card>
        </Col>
        <Col xs={24} md={10}>
          <Card title="稳定性">
            <Row gutter={[8, 12]}>
              <Col xs={24} md={12}>
                <Statistic title="走神次数" value={summary?.distractCount ?? 0} suffix="次" />
              </Col>
              <Col xs={24} md={12}>
                <Statistic title="走神时长" value={summary?.distractMinutes ?? 0} suffix="分钟" />
              </Col>
              <Col xs={24} md={12}>
                <Statistic title="最长连续专注" value={summary?.longestFocusMinutes ?? 0} suffix="分钟" />
              </Col>
              <Col xs={24} md={12}>
                <Statistic
                  title="专注波动"
                  value={summary?.volatility ?? 0}
                  precision={2}
                  suffix="/ 标准差"
                />
              </Col>
            </Row>
          </Card>
        </Col>
      </Row>

      <Row gutter={16}>
        <Col xs={24} md={12}>
          <Card title="状态构成">
            {(data?.composition ?? []).length === 0 ? (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无状态数据" />
            ) : (
              <Space direction="vertical" size={10} style={{ width: '100%' }}>
                {(data?.composition ?? []).map((item) => (
                  <div key={item.state}>
                    <Space style={{ width: '100%', justifyContent: 'space-between' }}>
                      <Text style={{ fontSize: 13 }}>{item.state}</Text>
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {item.minutes} 分钟 · {(item.ratio * 100).toFixed(0)}%
                      </Text>
                    </Space>
                    <Progress
                      percent={Math.round(item.ratio * 100)}
                      strokeColor={stateColor(item.state)}
                      showInfo={false}
                      size="small"
                    />
                  </div>
                ))}
              </Space>
            )}
          </Card>
        </Col>
        <Col xs={24} md={12}>
          <Card title="与班级对比 / 近 5 周趋势">
            <Row gutter={16}>
              <Col xs={24} md={12}>
                <Statistic
                  title="本生"
                  value={summary?.avgScore ?? '—'}
                  precision={summary?.avgScore != null ? 2 : undefined}
                />
              </Col>
              <Col xs={24} md={12}>
                <Statistic
                  title="班级均值"
                  value={comparison?.classAvg ?? '—'}
                  precision={comparison?.classAvg != null ? 2 : undefined}
                />
              </Col>
            </Row>
            <Space style={{ marginTop: 8 }} size={8} wrap>
              {comparison?.delta != null && (
                <Tag color={comparison.delta >= 0 ? 'green' : 'red'} icon={comparison.delta >= 0 ? <RiseOutlined /> : <FallOutlined />}>
                  {comparison.delta >= 0 ? '+' : ''}{comparison.delta.toFixed(2)} 分
                </Tag>
              )}
              {comparison?.percentile != null && <Tag>高于 {comparison.percentile.toFixed(0)}% 的同学</Tag>}
              {comparison?.classHighRate != null && <Tag>班级高专注率 {comparison.classHighRate}%</Tag>}
            </Space>
            <div style={{ width: '100%', height: 140, marginTop: 8 }}>
              <ResponsiveContainer>
                <LineChart data={trendData} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="label" fontSize={11} />
                  <YAxis domain={[0, 10]} fontSize={11} />
                  <RechartsTooltip formatter={(value) => [value == null ? '无数据' : `${Number(value).toFixed(2)} 分`, '平均专注度']} />
                  <ReferenceLine y={mediumMin} stroke="#faad14" strokeDasharray="3 3" />
                  <Line type="monotone" dataKey="score" stroke="#1890ff" strokeWidth={2} connectNulls dot={{ r: 3 }} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Card>
        </Col>
      </Row>

      {/* 课堂互动（不计入专注度） */}
      <Card
        title="课堂互动表现"
        extra={<Text type="secondary" style={{ fontSize: 12 }}>互动分不计入专注度</Text>}
      >
        <Row gutter={16}>
          <Col xs={12} sm={8}>
            <Statistic title="累计互动分" value={interactions?.totalScore ?? 0} />
          </Col>
          <Col xs={12} sm={8}>
            <Statistic title="答题数" value={interactions?.totalAnswered ?? 0} />
          </Col>
          <Col xs={12} sm={8}>
            <Statistic title="正确率" value={interactions?.accuracy ?? 0} suffix="%" />
          </Col>
        </Row>
        <div style={{ marginTop: 12 }}>
          {(interactions?.recent ?? []).length === 0 ? (
            <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无课堂互动记录" />
          ) : (
            <Space direction="vertical" size={8} style={{ width: '100%' }}>
              {(interactions?.recent ?? []).slice(0, 5).map((item) => (
                <Row key={item.responseId} justify="space-between" align="middle">
                  <Col flex="auto">
                    <Text style={{ fontSize: 13 }}>{item.stem}</Text>
                    <Text type="secondary" style={{ fontSize: 12, display: 'block' }}>
                      {item.title}
                      {item.date ? ` · ${dayjs(item.date).format('YYYY-MM-DD')}` : ''}
                      {item.answer ? ` · 作答：${item.answer}` : ''}
                    </Text>
                  </Col>
                  <Col>
                    {item.isCorrect ? <Tag color="green">+{item.score}</Tag> : <Tag color="red">错</Tag>}
                  </Col>
                </Row>
              ))}
            </Space>
          )}
        </div>
      </Card>

      {/* 第五层：解读与建议 + 可信度 */}
      <Card>
        <Space direction="vertical" size={8} style={{ width: '100%' }}>
          <Space>
            <BulbOutlined style={{ color: '#faad14' }} />
            <Text strong>解读与建议</Text>
          </Space>
          <Text>{insight?.suggestion || '暂无建议'}</Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            数据说明：本次共采集 {summary?.samples ?? 0} 帧，覆盖 {summary?.coveredMinutes ?? 0}/
            {summary?.totalMinutes ?? 0} 分钟（{coveredPct}%）
            {summary?.avgConfidence != null ? `，平均识别置信度 ${(summary.avgConfidence * 100).toFixed(0)}%` : ''}
            {summary?.lastRecordedAt ? `，最后记录 ${dayjs(summary.lastRecordedAt).format('HH:mm:ss')}` : ''}。
            未采集时段不计入专注度统计；系统仅提取人脸特征与姿态，不保存原始图像。
          </Text>
        </Space>
      </Card>
    </Space>
  );
};

export default StudentDetail;
