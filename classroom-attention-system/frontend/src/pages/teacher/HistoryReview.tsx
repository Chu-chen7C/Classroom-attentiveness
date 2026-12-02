/* eslint-disable @typescript-eslint/no-explicit-any */
import React, { useState, useEffect, useMemo } from 'react';
import {
  Card,
  Table,
  Select,
  Button,
  Tag,
  Space,
  Row,
  Col,
  Statistic,
  Timeline as AntTimeline,
  List,
  Progress,
  Tabs,
  Spin,
  Empty,
  Segmented,
  Switch,
  Typography,
  message,
} from 'antd';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip as RechartsTooltip,
  ResponsiveContainer,
  BarChart,
  Bar,
  ReferenceLine,
  LabelList,
  Cell,
} from 'recharts';
import {
  SearchOutlined,
  CalendarOutlined,
  TeamOutlined,
  EyeOutlined,
  FileTextOutlined,
  BarChartOutlined,
  ClockCircleOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
  UserOutlined,
  TrophyOutlined,
} from '@ant-design/icons';
import { getClassrooms } from '../../services/classroom';
import { getHistoryReview, type SessionData, type OverallStats } from '../../services/attention';
import { useAttentionScoring } from '../../hooks/useAttentionScoring';
import { asNumber, formatScore } from '../../utils/numbers';
import dayjs from 'dayjs';
import { useSearchParams } from 'react-router-dom';

const STATE_TYPE_MAP: Record<string, string> = {
  looking_forward: '正视前方',
  looking_left: '向左看',
  looking_right: '向右看',
  head_up: '抬头',
  head_down: '低头',
  eyes_closed: '闭眼',
  eyes_closed_both: '双眼闭合',
  eyes_closed_single: '单眼闭合',
  frowning: '皱眉',
  mouth_open: '张嘴',
  low_light: '光线不足',
};

const { Text } = Typography;

const STATE_COLOR_MAP: Record<string, string> = {
  looking_forward: '#52c41a',
  looking_left: '#faad14',
  looking_right: '#faad14',
  head_up: '#1890ff',
  head_down: '#f5222d',
  eyes_closed: '#f5222d',
  eyes_closed_both: '#f5222d',
  eyes_closed_single: '#ff7875',
  frowning: '#ff7a45',
  mouth_open: '#13c2c2',
  low_light: '#999999',
};

const HistoryReview = () => {
  const { highMin, mediumMin, scoreColor } = useAttentionScoring();
  // 支持从课表下钻：/history?classroomId=1&date=2026-11-30
  const [searchParams] = useSearchParams();
  const deepLinkClassId = searchParams.get('classroomId') || '';
  const deepLinkDate = searchParams.get('date') || '';
  const [selectedClassId, setSelectedClassId] = useState<string>(deepLinkClassId);
  const [classes, setClasses] = useState<{ id: string; name: string }[]>([]);
  const [activeTab, setActiveTab] = useState('overview');
  const [loading, setLoading] = useState(false);
  const [sessions, setSessions] = useState<SessionData[]>([]);
  const [overallStats, setOverallStats] = useState<OverallStats | null>(null);
  const [selectedSession, setSelectedSession] = useState<SessionData | null>(null);
  const [viewMode, setViewMode] = useState<'overall' | 'student'>('overall');
  const [selectedStudent, setSelectedStudent] = useState<string>('');
  const [days, setDays] = useState<number>(30);
  const [onlyWithData, setOnlyWithData] = useState<boolean>(true);

  useEffect(() => {
    loadClasses();
  }, []);

  useEffect(() => {
    if (selectedClassId) {
      loadHistoryData();
    }
  }, [selectedClassId, days, onlyWithData]);

  const loadClasses = async () => {
    try {
      const data = await getClassrooms();
      setClasses(data.map((c: any) => ({ id: c.id, name: c.name })));
    } catch (err) {
      console.error('[HistoryReview] 获取班级列表失败:', err);
    }
  };

  const loadHistoryData = async () => {
    if (!selectedClassId) return;
    setLoading(true);
    try {
      const result = await getHistoryReview(Number(selectedClassId), {
        days,
        limit: 30,
        onlyWithData,
      });
      const sessionList = result.sessions || [];
      setSessions(sessionList);
      setOverallStats(result.overallStats);
      setSelectedStudent('');
      if (sessionList.length > 0) {
        const matched = deepLinkDate
          ? sessionList.find(
              (s) => s.startTime && dayjs(s.startTime).format('YYYY-MM-DD') === deepLinkDate,
            )
          : undefined;
        if (deepLinkDate && !matched) {
          message.warning('该日期暂无课堂记录，已显示最近一次会话');
        }
        setSelectedSession(matched ?? sessionList[0]);
      } else {
        setSelectedSession(null);
      }
    } catch (err: any) {
      console.error('[HistoryReview] 获取历史数据失败:', err);
      message.error(err?.error || '获取历史数据失败');
    } finally {
      setLoading(false);
    }
  };

  const getSessionChartData = (session: SessionData, studentName?: string) => {
    if (!session.timeline || session.timeline.length === 0) return [];

    // 确定课程时间范围：优先 session 起止，缺失时回退到数据首尾，兜底一小时
    const dataTimes = session.timeline
      .map((item) => item.start_time)
      .filter((t): t is string => !!t)
      .sort();

    let start = session.startTime ? dayjs(session.startTime) : dayjs(dataTimes[0]);
    if (!start.isValid()) start = dayjs(dataTimes[0]);

    let end = session.endTime ? dayjs(session.endTime) : null;
    if (!end || !end.isValid() || end.isBefore(start) || end.diff(start, 'minute') <= 0) {
      end = dayjs(dataTimes[dataTimes.length - 1] || start).add(60, 'minute');
    }
    // 单次复盘最长按 4 小时截断，避免异常数据导致时间轴过长
    if (end.diff(start, 'minute') > 240) {
      end = start.add(240, 'minute');
    }

    // 按分钟聚合（整体或指定学生）
    const minuteMap: Record<string, { count: number; totalScore: number }> = {};
    session.timeline.forEach((item) => {
      if (!item.start_time) return;
      if (studentName && item.real_name !== studentName) return;
      const d = dayjs(item.start_time);
      if (!d.isValid()) return;
      const key = d.format('YYYY-MM-DD HH:mm');
      if (!minuteMap[key]) minuteMap[key] = { count: 0, totalScore: 0 };
      minuteMap[key].count++;
      minuteMap[key].totalScore += asNumber(item.attention_score);
    });

    // 生成完整分钟时间轴，缺失分钟补空，呈现整节课的时间跨度
    const points: { time: string; avgScore: number | null; records: number }[] = [];
    let cursor = start.startOf('minute');
    const endMinute = end.startOf('minute');
    while (cursor.isBefore(endMinute) || cursor.isSame(endMinute)) {
      const key = cursor.format('YYYY-MM-DD HH:mm');
      const data = minuteMap[key];
      points.push({
        time: cursor.format('HH:mm'),
        avgScore: data ? Math.round((data.totalScore / data.count) * 100) / 100 : null,
        records: data ? data.count : 0,
      });
      cursor = cursor.add(1, 'minute');
    }

    return points;
  };

  const getStateDistribution = (session: SessionData, studentName?: string) => {
    if (!session.timeline || session.timeline.length === 0) return [];

    const stateMap: Record<string, number> = {};
    session.timeline.forEach((item) => {
      if (studentName && item.real_name !== studentName) return;
      const state = item.state_type || 'unknown';
      stateMap[state] = (stateMap[state] || 0) + 1;
    });

    const total = Object.values(stateMap).reduce((sum, count) => sum + count, 0);
    return Object.entries(stateMap)
      .map(([state, count]) => {
        const percent = total > 0 ? Math.round((count / total) * 1000) / 10 : 0;
        return {
          name: STATE_TYPE_MAP[state] || state,
          value: count,
          percent,
          label: `${count}次 · ${percent}%`,
          color: STATE_COLOR_MAP[state] || '#999',
        };
      })
      .sort((a, b) => b.value - a.value);
  };

  const studentOptions = useMemo(() => {
    if (!selectedSession?.students) return [];
    return selectedSession.students.map((s) => ({
      value: s.real_name,
      label: `${s.real_name}（${s.student_number}）`,
    }));
  }, [selectedSession]);

  const handleViewModeChange = (value: string | number) => {
    const mode = value as 'overall' | 'student';
    setViewMode(mode);
    if (mode === 'student' && !selectedStudent && studentOptions.length > 0) {
      setSelectedStudent(studentOptions[0].value);
    }
  };

  const sessionColumns = [
    {
      title: '课堂名称',
      dataIndex: 'classroomName',
      key: 'classroomName',
      render: (text: string) => (
        <Space>
          <FileTextOutlined style={{ color: '#1890ff' }} />
          <span style={{ fontWeight: 500 }}>{text}</span>
        </Space>
      ),
    },
    {
      title: '上课时间',
      key: 'timeRange',
      render: (_: any, record: SessionData) => (
        <Space direction="vertical" size={0}>
          <span>{record.startTime || '-'}</span>
          <span style={{ color: '#999', fontSize: 12 }}>至 {record.endTime || '进行中'}</span>
        </Space>
      ),
    },
    {
      title: '平均专注度',
      dataIndex: 'avgScore',
      key: 'avgScore',
      render: (score: number) => {
        const n = asNumber(score);
        return (
          <Space>
            <EyeOutlined />
            <span>{formatScore(n)}分</span>
            <Progress percent={Math.round(n * 10)} size="small" style={{ width: 60 }} />
          </Space>
        );
      },
    },
    {
      title: '检测记录数',
      dataIndex: 'totalRecords',
      key: 'totalRecords',
      render: (count: number | null) => (
        <Tag color="blue">{count || 0}条</Tag>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      render: (status: string) => {
        if (status === 'ended') return <Tag color="default">已结束</Tag>;
        if (status === 'active') return <Tag color="processing">进行中</Tag>;
        return <Tag>{status}</Tag>;
      },
    },
    {
      title: '操作',
      key: 'action',
      render: (_: any, record: SessionData) => (
        <Button
          type="primary"
          size="small"
          icon={<BarChartOutlined />}
          onClick={() => setSelectedSession(record)}
        >
          查看详情
        </Button>
      ),
    },
  ];

  const renderTimelineContent = () => {
    if (!selectedSession) {
      return <Empty description="请从上方列表选择一次监控查看详情" />;
    }
    return (
      <Row gutter={16}>
        <Col xs={24} md={16}>
          <Card
            title={`${selectedSession.classroomName} - 状态时间线`}
            extra={
              <Tag color="blue">
                {selectedSession.windowSeconds ?? 3} 秒滑动窗平均
              </Tag>
            }
          >
            <AntTimeline mode="left">
              {(selectedSession.timeline || []).slice(0, 30).map((item: SessionData['timeline'][0], idx: number) => (
                <AntTimeline.Item
                  key={idx}
                  dot={
                    asNumber(item.attention_score) >= highMin ? (
                      <CheckCircleOutlined style={{ color: '#52c41a', fontSize: 14 }} />
                    ) : asNumber(item.attention_score) >= mediumMin ? (
                      <ClockCircleOutlined style={{ color: '#faad14', fontSize: 14 }} />
                    ) : (
                      <CloseCircleOutlined style={{ color: '#f5222d', fontSize: 14 }} />
                    )
                  }
                  color={STATE_COLOR_MAP[item.state_type] || '#999'}
                >
                  <Card size="small" style={{ marginBottom: 8 }}>
                    <Space direction="vertical" size={4} style={{ width: '100%' }}>
                      <Space>
                        <UserOutlined />
                        <span style={{ fontWeight: 600 }}>{item.real_name || '未知'}</span>
                        <Tag color={STATE_COLOR_MAP[item.state_type] || '#999'} style={{ margin: 0 }}>
                          {STATE_TYPE_MAP[item.state_type] || item.state_type}
                        </Tag>
                        <span style={{
                          fontWeight: 700,
                          color: scoreColor(asNumber(item.attention_score))
                        }}>
                          {formatScore(item.attention_score)}分
                        </span>
                      </Space>
                      <Space>
                        <ClockCircleOutlined />
                        <span>{item.start_time || '-'}</span>
                        {asNumber(item.duration_seconds) > 0 && (
                          <span style={{ color: '#999' }}>持续{asNumber(item.duration_seconds)}秒</span>
                        )}
                      </Space>
                      {item.state_details && (
                        <span style={{ color: '#666', fontSize: 12 }}>{item.state_details}</span>
                      )}
                    </Space>
                  </Card>
                </AntTimeline.Item>
              ))}
            </AntTimeline>
            {(selectedSession.timeline || []).length > 30 && (
              <div style={{ textAlign: 'center', marginTop: 16, color: '#999' }}>
                还有{(selectedSession.timeline || []).length - 30}条记录未显示...
              </div>
            )}
          </Card>
        </Col>
        <Col xs={12} sm={8}>
          <Card title="学生排名">
            {selectedSession.students && selectedSession.students.length > 0 ? (
              <List
                dataSource={selectedSession.students.slice(0, 10)}
                renderItem={(stu: SessionData['students'][0], index: number) => (
                  <List.Item style={{ padding: '10px 16px' }}>
                    <List.Item.Meta
                      avatar={
                        <span
                          style={{
                            width: 32,
                            height: 32,
                            borderRadius: '50%',
                            background:
                              index === 0 ? '#ffd700' :
                                index === 1 ? '#c0c0c0' :
                                  index === 2 ? '#cd7f32' : '#f0f0f0',
                            color: index < 3 ? '#fff' : '#666',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            fontWeight: 700,
                            fontSize: 14,
                          }}
                        >
                          {index + 1}
                        </span>
                      }
                      title={<span style={{ fontWeight: 500 }}>{stu.real_name}</span>}
                      description={`学号: ${stu.student_number}`}
                    />
                    <span style={{
                      fontWeight: 700,
                      fontSize: 18,
                      color: scoreColor(stu.avg_score),
                    }}>
                      {formatScore(stu.avg_score)}分
                    </span>
                  </List.Item>
                )}
              />
            ) : (
              <Empty description="暂无学生排名数据" />
            )}
          </Card>

          {overallStats?.topStudents && overallStats.topStudents.length > 0 && (
            <Card title="历史最佳" style={{ marginTop: 16 }}>
              <List
                dataSource={overallStats.topStudents.slice(0, 5)}
                renderItem={(stu: OverallStats['topStudents'][0], index: number) => (
                  <List.Item>
                    <List.Item.Meta
                      avatar={
                        <TrophyOutlined
                          style={{
                            color: index === 0 ? '#ffd700' : index === 1 ? '#c0c0c0' : '#cd7f32',
                            fontSize: 20,
                          }}
                        />
                      }
                      title={stu.name}
                      description={`共${stu.recordCount}条记录`}
                    />
                    <span style={{ fontWeight: 600, color: '#1890ff' }}>
                      {formatScore(stu.avgScore)}分
                    </span>
                  </List.Item>
                )}
              />
            </Card>
          )}
        </Col>
      </Row>
    );
  };

  if (!selectedClassId) {
    return (
      <div style={{ textAlign: 'center', padding: 120 }}>
        <CalendarOutlined style={{ fontSize: 64, color: '#d9d9d9' }} />
        <h3 style={{ color: '#999', marginTop: 16 }}>请选择班级查看历史数据</h3>
        <Select
          placeholder="选择班级"
          style={{ width: 250, marginTop: 24 }}
          onChange={(value) => setSelectedClassId(value)}
          options={classes.map((c) => ({ value: c.id, label: c.name }))}
        />
      </div>
    );
  }

  const currentStudentName = viewMode === 'student' ? selectedStudent : undefined;
  const trendData = selectedSession
    ? getSessionChartData(selectedSession, currentStudentName)
    : [];
  const stateDistData = selectedSession
    ? getStateDistribution(selectedSession, currentStudentName)
    : [];
  const validTrendPoints = trendData.filter((p) => p.avgScore != null).length;
  const currentStudentSummary = viewMode === 'student' && selectedSession
    ? selectedSession.students.find((s) => s.real_name === selectedStudent)
    : null;

  return (
    <div>
      <Card style={{ marginBottom: 24 }}>
        <Space size={16}>
          <Select
            placeholder="选择课程"
            style={{ width: 250 }}
            value={selectedClassId}
            onChange={setSelectedClassId}
            options={classes.map((c) => ({ value: c.id, label: c.name }))}
          />
          <Select
            value={days}
            onChange={setDays}
            style={{ width: 140 }}
            options={[
              { value: 7, label: '最近 7 天' },
              { value: 30, label: '最近 30 天' },
              { value: 90, label: '最近 90 天' },
            ]}
          />
          <Space size={6}>
            <Switch checked={onlyWithData} onChange={setOnlyWithData} />
            <span>仅看有数据</span>
          </Space>
          <Button type="primary" icon={<SearchOutlined />} onClick={loadHistoryData}>
            查询
          </Button>
        </Space>
      </Card>

      {loading ? (
        <div style={{ textAlign: 'center', padding: 80 }}>
          <Spin size="large" />
          <div style={{ marginTop: 16, color: '#999' }}>加载历史数据中...</div>
        </div>
      ) : sessions.length === 0 ? (
        <Empty description="暂无有效检测记录。请先在「摄像头监控」开启自动入库并完成一次完整监控" />
      ) : (
        <Tabs activeKey={activeTab} onChange={setActiveTab} items={[
          {
            key: 'overview',
            label: '数据概览',
            children: (
              <React.Fragment>
                <Row gutter={16} style={{ marginBottom: 24 }}>
                  <Col xs={12} md={6}>
                    <Card>
                      <Statistic
                        title="总监控次数"
                        value={overallStats?.totalSessions || 0}
                        prefix={<CalendarOutlined />}
                      />
                    </Card>
                  </Col>
                  <Col xs={12} md={6}>
                    <Card>
                      <Statistic
                        title="平均专注度"
                        value={overallStats?.overallAvgScore || 0}
                        suffix="/10"
                        precision={1}
                        valueStyle={{ color: '#1890ff' }}
                        prefix={<EyeOutlined />}
                      />
                    </Card>
                  </Col>
                  <Col xs={12} md={6}>
                    <Card>
                      <Statistic
                        title="检测记录总数"
                        value={overallStats?.totalRecords || 0}
                        valueStyle={{ color: '#52c41a' }}
                        prefix={<TeamOutlined />}
                      />
                    </Card>
                  </Col>
                  <Col xs={12} md={6}>
                    <Card>
                      <Statistic
                        title="参与学生数"
                        value={overallStats?.uniqueStudents || 0}
                        valueStyle={{ color: '#722ed1' }}
                        prefix={<UserOutlined />}
                      />
                    </Card>
                  </Col>
                </Row>

                <Row gutter={16} style={{ marginBottom: 16 }}>
                  <Col span={24}>
                    <Card size="small" styles={{ body: { padding: 12 } }}>
                      <Space size={16} wrap>
                        <Space size={8}>
                          <Text type="secondary">分析维度</Text>
                          <Segmented
                            value={viewMode}
                            onChange={handleViewModeChange}
                            options={[
                              { label: '整体概览', value: 'overall' },
                              { label: '学生个人', value: 'student' },
                            ]}
                          />
                        </Space>
                        {viewMode === 'student' && (
                          <Select
                            showSearch
                            allowClear
                            placeholder="输入姓名或学号搜索"
                            style={{ width: 260 }}
                            value={selectedStudent || undefined}
                            onChange={(v) => setSelectedStudent(v || '')}
                            options={studentOptions}
                            optionFilterProp="label"
                            filterOption={(input, option) =>
                              (option?.label ?? '').toString().toLowerCase().includes(input.trim().toLowerCase())
                            }
                          />
                        )}
                      </Space>
                    </Card>
                  </Col>
                </Row>

                {viewMode === 'student' && currentStudentSummary && (
                  <Row gutter={16} style={{ marginBottom: 16 }}>
                    <Col xs={12} md={6}>
                      <Card>
                        <Statistic
                          title="平均专注度"
                          value={asNumber(currentStudentSummary.avg_score)}
                          suffix="/10"
                          precision={1}
                          valueStyle={{ color: scoreColor(currentStudentSummary.avg_score) }}
                        />
                      </Card>
                    </Col>
                    <Col xs={12} md={6}>
                      <Card>
                        <Statistic
                          title="高专注次数"
                          value={currentStudentSummary.high_count}
                          valueStyle={{ color: '#52c41a' }}
                        />
                      </Card>
                    </Col>
                    <Col xs={12} md={6}>
                      <Card>
                        <Statistic
                          title="中专注次数"
                          value={currentStudentSummary.medium_count}
                          valueStyle={{ color: '#faad14' }}
                        />
                      </Card>
                    </Col>
                    <Col xs={12} md={6}>
                      <Card>
                        <Statistic
                          title="低专注次数"
                          value={currentStudentSummary.low_count}
                          valueStyle={{ color: '#f5222d' }}
                        />
                      </Card>
                    </Col>
                  </Row>
                )}

                <Row gutter={16} style={{ marginBottom: 24 }}>
                  <Col xs={24} md={16}>
                    <Card
                      title={
                        viewMode === 'student'
                          ? (selectedStudent ? `${selectedStudent} - 专注度趋势` : '学生专注度趋势')
                          : '班级专注度趋势'
                      }
                    >
                      <div style={{ height: 300 }}>
                        {trendData.length > 0 ? (
                          <ResponsiveContainer width="100%" height="100%" minWidth={300} minHeight={300}>
                            <AreaChart data={trendData} margin={{ top: 12, right: 24, left: 0, bottom: 0 }}>
                              <defs>
                                <linearGradient id="focusGradient" x1="0" y1="0" x2="0" y2="1">
                                  <stop offset="5%" stopColor="#1890ff" stopOpacity={0.35} />
                                  <stop offset="95%" stopColor="#1890ff" stopOpacity={0.02} />
                                </linearGradient>
                              </defs>
                              <CartesianGrid strokeDasharray="3 3" />
                              <XAxis
                                dataKey="time"
                                tick={{ fontSize: 11 }}
                                interval={Math.max(0, Math.floor(trendData.length / 8) - 1)}
                              />
                              <YAxis domain={[0, 10]} tickCount={6} />
                              <RechartsTooltip />
                              <ReferenceLine
                                y={highMin}
                                stroke="#52c41a"
                                strokeDasharray="4 4"
                                label={{ value: `高专注 ≥${highMin}`, fill: '#52c41a', fontSize: 11, position: 'insideTopRight' }}
                              />
                              <ReferenceLine
                                y={mediumMin}
                                stroke="#faad14"
                                strokeDasharray="4 4"
                                label={{ value: `中专注 ≥${mediumMin}`, fill: '#faad14', fontSize: 11, position: 'insideBottomRight' }}
                              />
                              <Area
                                type="monotone"
                                dataKey="avgScore"
                                stroke="#1890ff"
                                strokeWidth={2}
                                fill="url(#focusGradient)"
                                name="平均专注度"
                                unit="分"
                                connectNulls={false}
                                dot={validTrendPoints <= 20 ? { r: 3 } : false}
                                activeDot={{ r: 5 }}
                              />
                            </AreaChart>
                          </ResponsiveContainer>
                        ) : (
                          <Empty description={viewMode === 'student' && !selectedStudent ? '请选择学生' : '暂无趋势数据'} />
                        )}
                      </div>
                    </Card>
                  </Col>
                  <Col xs={12} sm={8}>
                    <Card
                      title={
                        viewMode === 'student'
                          ? (selectedStudent ? `${selectedStudent} - 状态分布` : '学生状态分布')
                          : '状态分布'
                      }
                    >
                      <div style={{ height: 300 }}>
                        {stateDistData.length > 0 ? (
                          <ResponsiveContainer width="100%" height="100%" minWidth={200} minHeight={300}>
                            <BarChart
                              data={stateDistData}
                              layout="vertical"
                              margin={{ top: 4, right: 72, left: 8, bottom: 4 }}
                            >
                              <CartesianGrid strokeDasharray="3 3" horizontal={false} />
                              <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} />
                              <YAxis type="category" dataKey="name" width={70} tick={{ fontSize: 11 }} />
                              <RechartsTooltip />
                              <Bar dataKey="value" name="次数" radius={[0, 4, 4, 0]} barSize={18}>
                                {stateDistData.map((entry, index) => (
                                  <Cell key={`cell-${index}`} fill={entry.color} />
                                ))}
                                <LabelList dataKey="label" position="right" fill="#333" fontSize={11} />
                              </Bar>
                            </BarChart>
                          </ResponsiveContainer>
                        ) : (
                          <Empty description={viewMode === 'student' && !selectedStudent ? '请选择学生' : '暂无分布数据'} />
                        )}
                      </div>
                    </Card>
                  </Col>
                </Row>

                <Card title="历史监控记录">
                  <Table
                    dataSource={sessions}
                    columns={sessionColumns}
                    rowKey="id"
                    pagination={{ pageSize: 8 }}
                  />
                </Card>
              </React.Fragment>
            )
          },
          {
            key: 'timeline',
            label: '状态时间线',
            children: renderTimelineContent()
          },
          {
            key: 'trends',
            label: '趋势分析',
            children: (
              <React.Fragment>
                <Row gutter={16}>
                  <Col span={24}>
                    <Card title="各次监控对比">
                      <div style={{ height: 400 }}>
                        {sessions.length > 0 ? (
                          <ResponsiveContainer width="100%" height="100%" minWidth={300} minHeight={400}>
                            <BarChart
                              data={sessions.map(s => ({
                                name: s.startTime?.substring(5, 16) || '未知',
                                avgScore: asNumber(s.avgScore),
                                records: s.totalRecords || 0,
                              }))}
                            >
                              <CartesianGrid strokeDasharray="3 3" />
                              <XAxis dataKey="name" tick={{ fontSize: 11 }} angle={-30} textAnchor="end" height={70} />
                              <YAxis domain={[0, 10]} />
                              <RechartsTooltip />
                              <Bar
                                dataKey="avgScore"
                                fill="#1890ff"
                                name="平均专注度"
                                radius={[4, 4, 0, 0]}
                              />
                            </BarChart>
                          </ResponsiveContainer>
                        ) : (
                          <Empty description="暂无趋势分析数据" />
                        )}
                      </div>
                    </Card>
                  </Col>
                </Row>
              </React.Fragment>
            )
          },
        ]} />
      )}
    </div>
  );
};

export default HistoryReview;
