import { useState, useEffect, useRef, useCallback } from 'react';
import {
  Row,
  Col,
  Card,
  Statistic,
  Progress,
  Table,
  Tag,
  Badge,
  Space,
  Alert,
  Button,
  Select,
  message,
} from 'antd';
import {
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip as RechartsTooltip,
  ResponsiveContainer,
  AreaChart,
  Area,
} from 'recharts';
import {
  EyeOutlined,
  TeamOutlined,
  WarningOutlined,
  ReloadOutlined,
  FullscreenOutlined,
} from '@ant-design/icons';
import type { AttentionData, ChartData } from '../../types';
import InteractionSuggestionFloat from '../../components/InteractionSuggestionFloat';
import { getClassrooms, type Classroom } from '../../services/classroom';
import {
  getRealtimeAttention,
  getRealtimeAttentionTrend,
  getAttentionAlerts,
  type RealtimeAttentionSummary,
  type AttentionAlert,
  classifyAttentionScore,
} from '../../services/attention';
import { useAttentionScoring } from '../../hooks/useAttentionScoring';

const ACTIVE_MONITOR_CLASSROOM_KEY = 'activeMonitorClassroomId';

const RealtimeMonitor = () => {
  const { scoreColor } = useAttentionScoring();
  const [currentTime, setCurrentTime] = useState(new Date());
  const [attentionData, setAttentionData] = useState<AttentionData[]>([]);
  const [summary, setSummary] = useState<RealtimeAttentionSummary | null>(null);
  const [chartData, setChartData] = useState<ChartData[]>([]);
  const [showSuggestion, setShowSuggestion] = useState(true);
  const [classrooms, setClassrooms] = useState<Classroom[]>([]);
  const [selectedClassroomId, setSelectedClassroomId] = useState<string>('');
  const [alerts, setAlerts] = useState<AttentionAlert[]>([]);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const pageRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const loadClassrooms = async () => {
      try {
        const data = await getClassrooms();
        setClassrooms(data);
        if (data.length > 0) {
          const savedClassId = localStorage.getItem(ACTIVE_MONITOR_CLASSROOM_KEY) || '';
          const preferred = data.find((c) => c.id === savedClassId)?.id || data[0].id;
          setSelectedClassroomId(preferred);
        }
      } catch {
        message.error('加载班级失败');
      }
    };
    loadClassrooms();
  }, []);

  useEffect(() => {
    if (!selectedClassroomId) return;

    // 每 3 秒取一次「最近 3 秒窗口平均分」，即一次刷新对应一个状态
    const timer = setInterval(() => {
      if (document.hidden) return;
      setCurrentTime(new Date());
      void updateRealtimeData(selectedClassroomId);
    }, 3000);

    void updateRealtimeData(selectedClassroomId);
    void updateTrend(selectedClassroomId);

    return () => clearInterval(timer);
  }, [selectedClassroomId]);

  // 趋势按 30 秒刷新即可（与 3 秒的实时列表解耦，减少请求量）
  useEffect(() => {
    if (!selectedClassroomId) return;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      void updateTrend(selectedClassroomId);
    }, 30000);
    return () => window.clearInterval(timer);
  }, [selectedClassroomId]);

  // 切回标签页时立即补一次数据
  useEffect(() => {
    if (!selectedClassroomId) return;
    const handleVisible = () => {
      if (document.hidden) return;
      void updateRealtimeData(selectedClassroomId);
      void updateTrend(selectedClassroomId);
      void loadAlerts(selectedClassroomId);
    };
    document.addEventListener('visibilitychange', handleVisible);
    return () => document.removeEventListener('visibilitychange', handleVisible);
  }, [selectedClassroomId]);

  useEffect(() => {
    if (selectedClassroomId) {
      localStorage.setItem(ACTIVE_MONITOR_CLASSROOM_KEY, selectedClassroomId);
    }
  }, [selectedClassroomId]);

  const loadAlerts = useCallback(async (classroomId: string) => {
    try {
      const result = await getAttentionAlerts(Number(classroomId));
      setAlerts(result.alerts || []);
    } catch {
      // 警报获取失败不影响主看板
    }
  }, []);

  useEffect(() => {
    if (!selectedClassroomId) {
      setAlerts([]);
      return;
    }
    void loadAlerts(selectedClassroomId);
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      void loadAlerts(selectedClassroomId);
    }, 30000);
    return () => window.clearInterval(timer);
  }, [selectedClassroomId, loadAlerts]);

  const requestSeqRef = useRef(0);
  const trendSeqRef = useRef(0);
  const lastErrorToastRef = useRef(0);

  const updateRealtimeData = async (classroomId: string) => {
    const requestId = ++requestSeqRef.current;
    try {
      const data = await getRealtimeAttention(Number(classroomId), 3);
      // 丢弃过期响应：切换班级后旧请求的返回不得覆盖新班级数据
      if (requestId !== requestSeqRef.current) return;
      setSummary(data.summary ?? null);
      const mapped = data.records.map((record) => {
        const offline = record.level === 'offline' || record.online === false;
        return {
          timestamp: record.timestamp ?? '',
          studentId: record.studentId,
          studentName: record.studentName,
          expressionType: offline ? '—' : record.expression,
          postureType: offline ? '—' : record.posture,
          attentionScore: offline ? 0 : Number(record.score),
          attentionLevel: offline
            ? 'offline'
            : classifyAttentionScore(Number(record.score)),
          behavior: offline
            ? 'offline'
            : (() => {
              const lvl = classifyAttentionScore(Number(record.score));
              return lvl === 'high' ? 'focused' : lvl === 'medium' ? 'distracted' : 'sleeping';
            })(),
        };
      }) as AttentionData[];
      setAttentionData(mapped);
    } catch {
      if (requestId !== requestSeqRef.current) return;
      // 轮询场景失败提示节流，避免每 5 秒弹一次错误
      const now = Date.now();
      if (now - lastErrorToastRef.current > 15000) {
        lastErrorToastRef.current = now;
        message.error('获取实时监控数据失败');
      }
    }
  };

  const updateTrend = async (classroomId: string) => {
    const requestId = ++trendSeqRef.current;
    try {
      const trend = await getRealtimeAttentionTrend(Number(classroomId), 60);
      if (requestId !== trendSeqRef.current) return;
      const points = trend.points ?? [];
      setChartData(
        points.map((p) => ({
          time: p.time,
          timestamp: p.timestamp,
          value: p.value,
          label: p.sampleCount > 0 ? `${p.sampleCount} 条` : undefined,
        }))
      );
    } catch {
      /* 趋势图失败不影响主看板 */
    }
  };

  const getAttentionLevelColor = (level: string) => {
    switch (level) {
    case 'high':
      return 'success';
    case 'medium':
      return 'warning';
    case 'low':
      return 'error';
    case 'offline':
      return 'default';
    default:
      return 'default';
    }
  };

  const getAttentionLevelText = (level: string) => {
    switch (level) {
    case 'high':
      return '高专注';
    case 'medium':
      return '中专注';
    case 'low':
      return '低专注';
    case 'offline':
      return '未检测';
    default:
      return '未知';
    }
  };

  const columns = [
    {
      title: '学号',
      dataIndex: 'studentId',
      key: 'studentId',
      width: 100,
    },
    {
      title: '姓名',
      dataIndex: 'studentName',
      key: 'studentName',
      width: 100,
    },
    {
      title: '头部状态',
      dataIndex: 'expressionType',
      key: 'expressionType',
      width: 100,
      render: (type: string) => {
        // 摄像头无法稳定识别眼部状态，此处只展示头部朝向（低头 / 正对）
        const map: Record<string, string> = {
          head_down: '低头',
          forward: '正对',
          looking: '正对',
          '—': '—',
        };
        return map[type] || type;
      },
    },
    {
      title: '姿态状态',
      dataIndex: 'postureType',
      key: 'postureType',
      width: 100,
      render: (type: string) => {
        const map: Record<string, string> = {
          sitting_upright: '坐姿端正',
          leaning_forward: '前倾',
          leaning_back: '后仰',
          lying_on_desk: '趴桌',
        };
        return map[type] || type;
      },
    },
    {
      title: '专注度得分',
      dataIndex: 'attentionScore',
      key: 'attentionScore',
      width: 120,
      render: (score: number, row: AttentionData) => {
        if (row.attentionLevel === 'offline') {
          return <span style={{ color: '#999' }}>—</span>;
        }
        return (
          <Progress
            percent={score * 10}
            size="small"
            strokeColor={scoreColor(score)}
            format={() => `${score.toFixed(1)}分`}
          />
        );
      },
    },
    {
      title: '专注等级',
      dataIndex: 'attentionLevel',
      key: 'attentionLevel',
      width: 100,
      render: (level: string) => (
        <Tag color={getAttentionLevelColor(level)}>{getAttentionLevelText(level)}</Tag>
      ),
    },
  ];

  useEffect(() => {
    const handleFullscreen = () => setIsFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener('fullscreenchange', handleFullscreen);
    return () => document.removeEventListener('fullscreenchange', handleFullscreen);
  }, []);

  const toggleFullscreen = async () => {
    const element = pageRef.current;
    if (!element) return;
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else {
        await element.requestFullscreen();
      }
    } catch {
      message.warning('当前浏览器不支持全屏');
    }
  };

  const onlineRows = attentionData.filter((s) => s.attentionLevel !== 'offline');  const enrolledCount = summary?.enrolledCount ?? summary?.totalStudents ?? attentionData.length;
  const onlineCount = summary?.onlineCount ?? onlineRows.length;
  const stats = {
    enrolledCount,
    onlineCount,
    highAttention: onlineRows.filter((s) => s.attentionLevel === 'high').length,
    mediumAttention: onlineRows.filter((s) => s.attentionLevel === 'medium').length,
    lowAttention: onlineRows.filter((s) => s.attentionLevel === 'low').length,
    avgScore: (summary?.avgScore ?? 0).toFixed(1),
  };

  return (
    <div ref={pageRef} style={{ background: isFullscreen ? '#f5f7fa' : undefined, padding: isFullscreen ? 16 : 0 }}>
      {/* 实时状态栏 */}
      <Alert
        message={
          <Space>
            <Badge status="processing" color="#f5222d" />
            <span style={{ fontWeight: 600 }}>实时监控中</span>
            <span style={{ color: '#666' }}>
              当前时间：{currentTime.toLocaleTimeString('zh-CN')}
            </span>
            <span style={{ color: '#94a3b8', fontSize: 12 }}>
              3 秒窗口平均 · 每 3 秒刷新
            </span>
          </Space>
        }
        type="info"
        showIcon={false}
        style={{ marginBottom: 24 }}
        action={
          <Space>
            <Button
              icon={<ReloadOutlined />}
              size="small"
              onClick={() => {
                if (!selectedClassroomId) return;
                void updateRealtimeData(selectedClassroomId);
                void updateTrend(selectedClassroomId);
                void loadAlerts(selectedClassroomId);
              }}
            >
              刷新
            </Button>
            <Button icon={<FullscreenOutlined />} size="small" onClick={() => void toggleFullscreen()}>
              {isFullscreen ? '退出全屏' : '全屏'}
            </Button>
          </Space>
        }
      />

      <Card style={{ marginBottom: 24 }}>
        <Space direction="vertical" style={{ width: '100%' }} size="small">
          <Space>
            <span>监控班级：</span>
            <Select
              value={selectedClassroomId}
              style={{ width: 260 }}
              onChange={setSelectedClassroomId}
              options={classrooms.map((c) => ({ value: c.id, label: c.name }))}
            />
          </Space>
          {enrolledCount > 0 && onlineCount === 0 && (
            <Alert
              type="warning"
              showIcon
              message="暂无监控写入数据"
              description="列表已与「已录入人脸」学生对齐。请在「摄像头监控」页开启监控并打开「自动记录」，且确保学生能被识别到姓名（非「未知」），本页才会显示最新得分（近 30 分钟）。"
            />
          )}
        </Space>
      </Card>

      {alerts.length > 0 && (
        <Space direction="vertical" size={8} style={{ width: '100%', marginBottom: 24 }}>
          {alerts.map((alert) => (
            <Alert
              key={alert.code}
              type={alert.level === 'warning' || alert.level === 'critical' ? 'warning' : 'info'}
              showIcon
              message={alert.title}
              description={alert.detail}
            />
          ))}
        </Space>
      )}

      {/* 统计卡片 */}
      <Row gutter={16} style={{ marginBottom: 24 }}>
        <Col xs={24} sm={12} lg={4}>
          <Card>
            <Statistic
              title="已录入人数"
              value={stats.enrolledCount}
              suffix={stats.onlineCount > 0 ? `在线 ${stats.onlineCount}` : undefined}
              prefix={<TeamOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={5}>
          <Card>
            <Statistic
              title="平均专注度"
              value={stats.avgScore}
              suffix="/10"
              precision={1}
              valueStyle={{ color: '#1890ff' }}
              prefix={<EyeOutlined />}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={5}>
          <Card>
            <Statistic
              title="高专注人数"
              value={stats.highAttention}
              suffix={`/${stats.onlineCount || '—'}`}
              valueStyle={{ color: '#52c41a' }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={5}>
          <Card>
            <Statistic
              title="中专注人数"
              value={stats.mediumAttention}
              suffix={`/${stats.onlineCount || '—'}`}
              valueStyle={{ color: '#faad14' }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={5}>
          <Card>
            <Statistic
              title="低专注人数"
              value={stats.lowAttention}
              suffix={`/${stats.onlineCount || '—'}`}
              valueStyle={{ color: '#f5222d' }}
              prefix={<WarningOutlined />}
            />
          </Card>
        </Col>
      </Row>

      {/* 专注度曲线图 */}
      <Row gutter={16} style={{ marginBottom: 24 }}>
        <Col span={24}>
          <Card title="课堂专注度趋势（近1小时）" extra={<Tag color="red">实时</Tag>}>
            <div style={{ height: 300 }}>
              <ResponsiveContainer width="100%" height="100%" minWidth={300} minHeight={300}>
                <AreaChart data={chartData}>
                  <defs>
                    <linearGradient id="colorValue" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#1890ff" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="#1890ff" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis
                    dataKey="time"
                    interval="preserveStartEnd"
                    minTickGap={40}
                  />
                  <YAxis domain={[0, 10]} />
                  <RechartsTooltip
                    labelFormatter={(_label: any, payload: any[]) => {
                      const ts = payload?.[0]?.payload?.timestamp;
                      return ts ? `时间：${ts}` : _label;
                    }}
                    formatter={(value) => {
                      const numeric = typeof value === 'number' ? value : Number(value);
                      if (!Number.isFinite(numeric)) {
                        return ['无数据', '专注度'];
                      }
                      return [`${numeric.toFixed(1)}分`, '专注度'];
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="value"
                    connectNulls
                    stroke="#1890ff"
                    fillOpacity={1}
                    fill="url(#colorValue)"
                    strokeWidth={2}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          </Card>
        </Col>
      </Row>

      {/* 学生专注度列表 */}
      <Row gutter={16}>
        <Col span={24}>
          <Card
            title="学生实时专注度（与已录入名单一致）"
            extra={
              <Space>
                <Tag>已录入 {stats.enrolledCount} 人</Tag>
                <Tag color="processing">在线 {stats.onlineCount} 人</Tag>
                <Tag color="success">高专注: {stats.highAttention}人</Tag>
                <Tag color="warning">中专注: {stats.mediumAttention}人</Tag>
                <Tag color="error">低专注: {stats.lowAttention}人</Tag>
              </Space>
            }
          >
            <Table
              dataSource={attentionData}
              columns={columns}
              rowKey="studentId"
              pagination={{ pageSize: 10 }}
              size="small"
              scroll={{ x: 800 }}
            />
          </Card>
        </Col>
      </Row>

      {/* 互动建议悬浮窗 */}
      <InteractionSuggestionFloat
        visible={showSuggestion}
        onClose={() => setShowSuggestion(false)}
        classroomId={selectedClassroomId}
      />
    </div>
  );
};

export default RealtimeMonitor;
