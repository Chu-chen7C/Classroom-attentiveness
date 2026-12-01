/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  DatePicker,
  Row,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from 'antd';
import type { ColumnsType } from 'antd/es/table';
import {
  ArrowLeftOutlined,
  CalendarOutlined,
  ClockCircleOutlined,
  DownloadOutlined,
  LeftOutlined,
  ReloadOutlined,
  RightOutlined,
  TeamOutlined,
  TrophyOutlined,
  UserOutlined,
} from '@ant-design/icons';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from 'recharts';
import dayjs from 'dayjs';
import type { Dayjs } from 'dayjs';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { getCourseData, downloadCourseReport, getCourseQuality, getCourseEngagement, type CourseDataResponse, type CourseStudentRow, type CourseQuality, type CourseEngagement } from '../../services/schedule';
import EmptyState from '../../components/EmptyState';
import { useAttentionScoring } from '../../hooks/useAttentionScoring';

const { Title, Text } = Typography;

const WEEKDAY_LABELS = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日'];

const LEVEL_META: Record<CourseStudentRow['level'], { label: string; color: string }> = {
  high: { label: '高', color: 'green' },
  medium: { label: '中', color: 'orange' },
  low: { label: '低', color: 'red' },
  none: { label: '未采集', color: 'default' },
};

const CourseData = () => {
  const navigate = useNavigate();
  const { scheduleId = '' } = useParams<{ scheduleId: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const date = searchParams.get('date') || '';
  const { highMin, mediumMin } = useAttentionScoring();

  const [data, setData] = useState<CourseDataResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [quality, setQuality] = useState<CourseQuality | null>(null);
  const [activeTab, setActiveTab] = useState('overview');
  const [engagement, setEngagement] = useState<CourseEngagement | null>(null);

  const loadData = useCallback(async () => {
    if (!scheduleId) return;
    setLoading(true);
    setError(null);
    try {
      const [result, qualityResult, engagementResult] = await Promise.all([
        getCourseData(scheduleId, date),
        getCourseQuality(scheduleId, date).catch(() => null),
        getCourseEngagement(scheduleId, date).catch(() => null),
      ]);
      setData(result);
      setQuality(qualityResult);
      setEngagement(engagementResult);
    } catch (err: any) {
      const text = err?.error || '加载课程数据失败';
      setError(text);
      message.error(text);
    } finally {
      setLoading(false);
    }
  }, [scheduleId, date]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleExport = async () => {
    const targetDate = data?.window.date || date;
    if (!scheduleId || !targetDate) return;
    setExporting(true);
    try {
      await downloadCourseReport(scheduleId, targetDate);
      message.success('课后报告已开始下载');
    } catch (err: any) {
      message.error(err?.message || '导出失败');
    } finally {
      setExporting(false);
    }
  };

  const students = data?.students ?? [];

  const chartData = useMemo(
    () =>
      students
        .filter((s) => s.samples > 0)
        .slice(0, 20)
        .map((s) => ({
          name: s.name,
          score: s.avgScore ?? 0,
          level: s.level,
        })),
    [students],
  );

  const columns: ColumnsType<CourseStudentRow> = [
    {
      title: '学号',
      dataIndex: 'studentNumber',
      width: 130,
      render: (value: string) => <Text type="secondary">{value}</Text>,
    },
    {
      title: '姓名',
      dataIndex: 'name',
      width: 110,
      render: (value: string, row) => (
        <Space size={6}>
          <Text strong>{value}</Text>
          {row.samples === 0 && <Tag>未采集</Tag>}
        </Space>
      ),
    },
    {
      title: '平均专注度',
      dataIndex: 'avgScore',
      width: 130,
      align: 'center',
      sorter: (a, b) => (a.avgScore ?? -1) - (b.avgScore ?? -1),
      render: (value: number | null) =>
        value == null ? <Text type="secondary">—</Text> : <Text strong>{value.toFixed(2)}</Text>,
    },
    {
      title: '等级',
      dataIndex: 'level',
      width: 100,
      align: 'center',
      filters: Object.entries(LEVEL_META).map(([value, meta]) => ({ text: meta.label, value })),
      onFilter: (value, row) => row.level === value,
      render: (level: CourseStudentRow['level']) => (
        <Tag color={LEVEL_META[level].color}>{LEVEL_META[level].label}</Tag>
      ),
    },
    {
      title: '高专注占比',
      dataIndex: 'highRate',
      width: 170,
      sorter: (a, b) => a.highRate - b.highRate,
      render: (rate: number, row) => (
        <Space size={8} style={{ width: '100%' }}>
          <div style={{ width: 90 }}>
            <div
              style={{
                height: 8,
                borderRadius: 4,
                background: '#f0f0f0',
                overflow: 'hidden',
              }}
            >
              <div
                style={{
                  width: `${Math.min(100, rate)}%`,
                  height: '100%',
                  background: row.level === 'none' ? '#d9d9d9' : '#52c41a',
                }}
              />
            </div>
          </div>
          <Text style={{ fontSize: 12 }}>{rate.toFixed(1)}%</Text>
        </Space>
      ),
    },
    {
      title: '采样数',
      dataIndex: 'samples',
      width: 90,
      align: 'right',
      sorter: (a, b) => a.samples - b.samples,
    },
    {
      title: '主要状态',
      dataIndex: 'dominantState',
      width: 110,
      render: (value: string) => (value ? <Tag color="blue">{value}</Tag> : <Text type="secondary">—</Text>),
    },
    {
      title: '最近记录',
      dataIndex: 'lastRecordedAt',
      width: 110,
      render: (value: string | null) =>
        value ? <Text style={{ fontSize: 12 }}>{dayjs(value).format('HH:mm:ss')}</Text> : <Text type="secondary">—</Text>,
    },
  ];

  const schedule = data?.schedule;
  const summary = data?.summary;

  const goDate = (target: Dayjs) => setSearchParams({ date: target.format('YYYY-MM-DD') });
  const baseDate = date ? dayjs(date) : dayjs();
  const currentWeekOccurrence = () => {
    const today = dayjs();
    const monday = today.subtract((today.day() + 6) % 7, 'day').startOf('day');
    return monday.add((schedule?.weekday ?? 1) - 1, 'day');
  };

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card loading={loading && !data}>
        <Row gutter={[16, 16]} align="middle">
          <Col flex="auto">
            <Space direction="vertical" size={2}>
              <Space wrap>
                <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/schedule')}>
                  返回课表
                </Button>
                <Button icon={<ReloadOutlined />} onClick={() => void loadData()} loading={loading}>
                  刷新
                </Button>
                <Button
                  type="primary"
                  icon={<DownloadOutlined />}
                  loading={exporting}
                  onClick={() => void handleExport()}
                >
                  导出课后报告
                </Button>
                <Button icon={<LeftOutlined />} onClick={() => goDate(baseDate.subtract(7, 'day'))} />
                <Button onClick={() => goDate(currentWeekOccurrence())}>本周</Button>
                <Button icon={<RightOutlined />} onClick={() => goDate(baseDate.add(7, 'day'))} />
                <DatePicker
                  value={date ? dayjs(date) : null}
                  onChange={(value) => value && goDate(value)}
                  allowClear={false}
                  suffixIcon={<CalendarOutlined />}
                  style={{ width: 150 }}
                />
              </Space>
              <Title level={4} style={{ margin: '8px 0 0' }}>
                {schedule?.courseName || '课程检测数据'}
              </Title>
              {schedule && data && (
                <Text type="secondary">
                  {WEEKDAY_LABELS[schedule.weekday]} 第 {schedule.sectionStart}
                  {schedule.sectionEnd > schedule.sectionStart ? `–${schedule.sectionEnd}` : ''} 节
                  （{data.window.startTime}–{data.window.endTime}） · {data.window.date} · 班级 {schedule.classroomName}
                  {schedule.lecturer ? ` · 授课 ${schedule.lecturer}` : ''}
                  {schedule.location ? ` · ${schedule.location}` : ''}
                </Text>
              )}
              {schedule && data && data.boundSessions.length > 0 && (
                <Text type="secondary" style={{ display: 'block', marginTop: 6 }}>
                  <Tag color="green">已绑定 {data.boundSessions.length} 个监控会话</Tag>
                  最近一次 {data.boundSessions[0].startTime?.slice(0, 16) || '—'} · 平均{' '}
                  {data.boundSessions[0].avgScore ?? '—'} 分
                </Text>
              )}
            </Space>
          </Col>
        </Row>
      </Card>

      {error && <Alert type="error" showIcon message={error} />}

      {data?.source === 'attention' && (
        <Alert
          type="warning"
          showIcon
          message="本次数据来自 AttentionData（BehaviorDetail 在该时间段无记录），状态分布可能缺失"
        />
      )}

      {summary && summary.samples === 0 && (
        <Alert
          type="info"
          showIcon
          message="该时间段暂无采集数据"
          description={`${data?.window.date || ''} ${data?.window.startTime || ''}–${data?.window.endTime || ''} 没有检测记录。可切换到其他周次查看；若这节课尚未开始，请先在教室开启「摄像头监控」，学生专注度数据才会产生。`}
        />
      )}

      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        items={[
          { key: 'overview', label: '概览' },
          { key: 'quality', label: '数据质量' },
          { key: 'students', label: `学生明细 (${students.length})` },
        ]}
      />

      {activeTab === 'overview' && (
      <Row gutter={16}>
        <Col xs={12} md={6}>
          <Card>
            <Statistic
              title={<Space size={4}><TeamOutlined />班级人数</Space>}
              value={summary?.students ?? 0}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card>
            <Statistic
              title={<Space size={4}><UserOutlined />已采集</Space>}
              value={summary?.recordedStudents ?? 0}
              suffix={`/ ${summary?.students ?? 0}`}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card>
            <Statistic
              title={<Space size={4}><TrophyOutlined />班级平均专注度</Space>}
              value={summary?.avgScore ?? '—'}
              precision={summary?.avgScore != null ? 2 : undefined}
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card>
            <Statistic
              title={<Space size={4}><ClockCircleOutlined />采样数 / 高专注率</Space>}
              value={summary?.samples ?? 0}
              suffix={
                summary && summary.samples > 0 ? ` / ${summary.highRate.toFixed(1)}%` : ''
              }
            />
          </Card>
        </Col>
      </Row>
      )}

      {activeTab === 'quality' && quality && quality.summary.frames > 0 && (
        <Card
          title={
            <Space>
              数据可靠性
              <Tag color="blue">负责任 AI</Tag>
            </Space>
          }
          size="small"
          style={{ marginBottom: 16 }}
        >
          <Row gutter={16}>
            <Col xs={12} md={6}>
              <Statistic
                title="识别覆盖率"
                value={Math.round(quality.summary.coverageRate * 100)}
                suffix="%"
              />
            </Col>
            <Col xs={12} md={6}>
              <Statistic
                title="采样覆盖"
                value={`${quality.summary.coveredMinutes}/${quality.summary.totalMinutes}`}
                suffix="分钟"
              />
            </Col>
            <Col xs={12} md={6}>
              <Statistic
                title="平均置信度"
                value={
                  quality.summary.avgConfidence != null
                    ? Math.round(quality.summary.avgConfidence * 100)
                    : '—'
                }
                suffix="%"
              />
            </Col>
            <Col xs={12} md={6}>
              <Statistic title="已采集学生" value={quality.summary.studentCount} suffix="人" />
            </Col>
          </Row>

          {quality.notes.length > 0 && (
            <Alert
              type="warning"
              showIcon
              style={{ marginTop: 12 }}
              message="数据提示"
              description={
                <ul style={{ margin: 0, paddingLeft: 18 }}>
                  {quality.notes.map((note) => (
                    <li key={note}>{note}</li>
                  ))}
                </ul>
              }
            />
          )}

          {quality.lowCoverageStudents.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <Text type="secondary" style={{ fontSize: 12 }}>
                覆盖不足 50% 的学生（可能座位偏后、遮挡或未录入人脸）：
              </Text>
              <div style={{ marginTop: 6 }}>
                <Space wrap size={6}>
                  {quality.lowCoverageStudents.map((student) => (
                    <Tag key={student.id} color="default">
                      {student.name} {Math.round(student.coverageRate * 100)}%
                    </Tag>
                  ))}
                </Space>
              </div>
            </div>
          )}

          {quality.regions.some((region) => region.avgScore != null) && (
            <div style={{ marginTop: 12 }}>
              <Text type="secondary" style={{ fontSize: 12 }}>
                画面区域对比（按人脸纵向位置，用于发现视角偏差）
              </Text>
              <div style={{ width: '100%', height: 170 }}>
                <ResponsiveContainer>
                  <BarChart
                    data={quality.regions.map((region) => ({
                      label: region.label,
                      score: region.avgScore ?? 0,
                    }))}
                    margin={{ top: 8, right: 12, left: -16, bottom: 0 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="label" fontSize={11} />
                    <YAxis domain={[0, 10]} fontSize={11} />
                    <RechartsTooltip
                      formatter={(value) => [`${Number(value).toFixed(2)} 分`, '平均专注度']}
                    />
                    <Bar dataKey="score" radius={[3, 3, 0, 0]}>
                      {quality.regions.map((region) => (
                        <Cell
                          key={region.band}
                          fill={
                            (region.avgScore ?? 0) >= highMin
                              ? '#52c41a'
                              : (region.avgScore ?? 0) >= mediumMin
                                ? '#faad14'
                                : '#fa8c16'
                          }
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </Card>
      )}

      {activeTab === 'quality' && engagement && engagement.series.length > 0 && (
        <Card
          title={
            <Space>
              专注 × 互动
              <Tag color="purple">关联分析</Tag>
            </Space>
          }
          size="small"
          style={{ marginBottom: 16 }}
        >
          <Row gutter={16}>
            <Col xs={8}>
              <Statistic title="参与互动" value={engagement.summary.participants} suffix="人" />
            </Col>
            <Col xs={8}>
              <Statistic
                title="参与学生平均专注"
                value={engagement.summary.avgScoreWithInteraction ?? '—'}
                precision={engagement.summary.avgScoreWithInteraction != null ? 2 : undefined}
              />
            </Col>
            <Col xs={8}>
              <Statistic
                title="未参与平均专注"
                value={engagement.summary.avgScoreWithoutInteraction ?? '—'}
                precision={engagement.summary.avgScoreWithoutInteraction != null ? 2 : undefined}
              />
            </Col>
          </Row>

          <div style={{ width: '100%', height: 220, marginTop: 8 }}>
            <ResponsiveContainer>
              <ScatterChart margin={{ top: 8, right: 16, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis
                  type="number"
                  dataKey="answered"
                  name="答题数"
                  fontSize={11}
                  allowDecimals={false}
                  label={{ value: '答题数', position: 'insideBottom', offset: -2, fontSize: 11 }}
                />
                <YAxis
                  type="number"
                  dataKey="avgScore"
                  name="平均专注度"
                  domain={[0, 10]}
                  fontSize={11}
                />
                <RechartsTooltip
                  cursor={{ strokeDasharray: '3 3' }}
                  content={({ active, payload }: any) => {
                    if (!active || !payload?.length) return null;
                    const point = payload[0].payload as CourseEngagement['series'][0];
                    return (
                      <div
                        style={{
                          background: '#fff',
                          border: '1px solid #f0f0f0',
                          borderRadius: 6,
                          padding: '6px 8px',
                          fontSize: 12,
                        }}
                      >
                        <div>
                          <strong>{point.name}</strong>
                        </div>
                        <div>
                          答题 {point.answered} 次 · 互动分 {point.interactionScore}
                        </div>
                        <div>平均专注 {point.avgScore ?? '—'}</div>
                      </div>
                    );
                  }}
                />
                <Scatter data={engagement.series} fill="#1890ff">
                  {engagement.series.map((item) => (
                    <Cell
                      key={item.studentId}
                      fill={
                        (item.avgScore ?? 0) >= highMin
                          ? '#52c41a'
                          : (item.avgScore ?? 0) >= mediumMin
                            ? '#faad14'
                            : '#fa8c16'
                      }
                    />
                  ))}
                </Scatter>
              </ScatterChart>
            </ResponsiveContainer>
          </div>

          <Alert type="info" showIcon message={engagement.insight} style={{ marginTop: 8 }} />
          <Text type="secondary" style={{ fontSize: 12 }}>
            样本较小时相关性仅作参考，不代表因果关系；横轴为答题次数，纵轴为该生本节平均专注度。
          </Text>
        </Card>
      )}

      {activeTab === 'quality'
        && !(quality && quality.summary.frames > 0)
        && !(engagement && engagement.series.length > 0) && (
        <EmptyState
          title="暂无数据质量数据"
          description="该时间段没有采集记录，先去开启课堂监控，才有识别覆盖率与关联分析。"
          actionText="去摄像头监控"
          onAction={() => navigate('/monitor')}
        />
      )}

      {activeTab === 'overview' && chartData.length > 0 && (
        <Card title="各学生平均专注度">
          <div style={{ width: '100%', height: 260 }}>
            <ResponsiveContainer>
              <BarChart data={chartData} margin={{ top: 8, right: 16, left: -8, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis dataKey="name" interval={0} angle={-20} textAnchor="end" height={56} fontSize={12} />
                <YAxis domain={[0, 10]} />
                <RechartsTooltip
                  formatter={(value) => [`${Number(value).toFixed(2)} 分`, '平均专注度']}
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
                <Bar dataKey="score" radius={[4, 4, 0, 0]}>
                  {chartData.map((entry) => (
                    <Cell
                      key={entry.name}
                      fill={entry.level === 'high' ? '#52c41a' : entry.level === 'medium' ? '#faad14' : '#f5222d'}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      )}

      {activeTab === 'students' && (
      <Card
        title={
          <Space>
            学生明细
            <Text type="secondary" style={{ fontWeight: 400, fontSize: 12 }}>
              共 {students.length} 人，按平均专注度排序；点击任一学生查看个人专注画像
            </Text>
          </Space>
        }
      >
        {students.length === 0 && !loading ? (
          <EmptyState
            title="该班级暂无学生"
            description="可以先去「班级管理」添加学生，再回到这里查看课程数据。"
            actionText="去班级管理"
            onAction={() => navigate('/classes')}
          />
        ) : (
          <Table<CourseStudentRow>
            rowKey="id"
            dataSource={students}
            columns={columns}
            loading={loading}
            pagination={false}
            size="middle"
            scroll={{ x: 960 }}
            rowClassName={(row) => (row.samples === 0 ? 'course-row-empty' : '')}
            onRow={(row) => ({
              onClick: () => {
                const targetDate = data?.window.date || date;
                navigate(`/schedule/${scheduleId}/students/${row.id}?date=${targetDate}`);
              },
              style: { cursor: 'pointer' },
            })}
          />
        )}
      </Card>
      )}
    </Space>
  );
};

export default CourseData;
