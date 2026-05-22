import { useState, useEffect } from 'react';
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
import { getRealtimeAttention } from '../../services/attention';

const ACTIVE_MONITOR_CLASSROOM_KEY = 'activeMonitorClassroomId';

const debugLog = (message: string, data: Record<string, unknown>, hypothesisId: string) => {
  // #region agent log
  fetch('http://127.0.0.1:7477/ingest/35d9631c-f20d-4a6f-b8f5-3cb1894ce70e',{method:'POST',headers:{'Content-Type':'application/json','X-Debug-Session-Id':'07de84'},body:JSON.stringify({sessionId:'07de84',runId:'pre-fix',hypothesisId: hypothesisId,location:'frontend/src/pages/teacher/RealtimeMonitor.tsx',message,data,timestamp:Date.now()})}).catch(()=>{});
  // #endregion
};

const RealtimeMonitor = () => {
  const [currentTime, setCurrentTime] = useState(new Date());
  const [attentionData, setAttentionData] = useState<AttentionData[]>([]);
  const [chartData, setChartData] = useState<ChartData[]>([]);
  const [showSuggestion, setShowSuggestion] = useState(true);
  const [classrooms, setClassrooms] = useState<Classroom[]>([]);
  const [selectedClassroomId, setSelectedClassroomId] = useState<string>('');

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

    const timer = setInterval(() => {
      setCurrentTime(new Date());
      updateRealtimeData(selectedClassroomId);
    }, 5000);

    updateRealtimeData(selectedClassroomId);

    return () => clearInterval(timer);
  }, [selectedClassroomId]);

  useEffect(() => {
    if (selectedClassroomId) {
      localStorage.setItem(ACTIVE_MONITOR_CLASSROOM_KEY, selectedClassroomId);
    }
  }, [selectedClassroomId]);

  const updateRealtimeData = async (classroomId: string) => {
    try {
      const data = await getRealtimeAttention(Number(classroomId));
      debugLog('realtime_monitor_response', {
        classroomId,
        records: data.records?.length || 0,
        summaryTotalStudents: data.summary?.totalStudents ?? 0,
        summaryAvgScore: data.summary?.avgScore ?? 0,
      }, 'H4');
      const mapped = data.records.map((record) => ({
        timestamp: record.timestamp,
        studentId: record.studentId,
        studentName: record.studentName,
        expressionType: record.expression,
        postureType: record.posture,
        attentionScore: Number(record.score),
        behavior:
          record.level === 'high'
            ? 'focused'
            : record.level === 'medium'
              ? 'distracted'
              : 'sleeping',
        attentionLevel: record.level,
      })) as AttentionData[];
      setAttentionData(mapped);

      setChartData((prev) => {
        const next = [...prev];
        if (next.length >= 12) next.shift();
        next.push({
          time: new Date().toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }),
          value: Number(data.summary?.avgScore || 0),
        });
        return next;
      });
    } catch {
      debugLog('realtime_monitor_error', {
        classroomId,
      }, 'H4');
      message.error('获取实时监控数据失败');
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
      title: '表情状态',
      dataIndex: 'expressionType',
      key: 'expressionType',
      width: 100,
      render: (type: string) => {
        const map: Record<string, string> = {
          looking: '正视',
          head_down: '低头',
          eyes_closed: '闭眼',
          frowning: '皱眉',
          neutral: '中性',
          other: '其他',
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
      render: (score: number) => (
        <Progress
          percent={score * 10}
          size="small"
          strokeColor={score >= 8 ? '#52c41a' : score >= 5 ? '#faad14' : '#f5222d'}
          format={() => `${score.toFixed(1)}分`}
        />
      ),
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

  // 统计数据
  const stats = {
    totalStudents: attentionData.length,
    highAttention: attentionData.filter((s) => s.attentionLevel === 'high').length,
    mediumAttention: attentionData.filter((s) => s.attentionLevel === 'medium').length,
    lowAttention: attentionData.filter((s) => s.attentionLevel === 'low').length,
    avgScore: attentionData.length
      ? (attentionData.reduce((sum, s) => sum + s.attentionScore, 0) / attentionData.length).toFixed(1)
      : '0',
  };

  return (
    <div>
      {/* 实时状态栏 */}
      <Alert
        message={
          <Space>
            <Badge status="processing" color="#f5222d" />
            <span style={{ fontWeight: 600 }}>实时监控中</span>
            <span style={{ color: '#666' }}>
              当前时间：{currentTime.toLocaleTimeString('zh-CN')}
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
              onClick={() => selectedClassroomId && updateRealtimeData(selectedClassroomId)}
            >
              刷新
            </Button>
            <Button icon={<FullscreenOutlined />} size="small">
              全屏
            </Button>
          </Space>
        }
      />

      <Card style={{ marginBottom: 24 }}>
        <Space>
          <span>监控班级：</span>
          <Select
            value={selectedClassroomId}
            style={{ width: 260 }}
            onChange={setSelectedClassroomId}
            options={classrooms.map((c) => ({ value: c.id, label: c.name }))}
          />
        </Space>
      </Card>

      {/* 统计卡片 */}
      <Row gutter={16} style={{ marginBottom: 24 }}>
        <Col xs={24} sm={12} lg={4}>
          <Card>
            <Statistic
              title="课堂人数"
              value={stats.totalStudents}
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
              suffix={`/${stats.totalStudents}`}
              valueStyle={{ color: '#52c41a' }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={5}>
          <Card>
            <Statistic
              title="中专注人数"
              value={stats.mediumAttention}
              suffix={`/${stats.totalStudents}`}
              valueStyle={{ color: '#faad14' }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={5}>
          <Card>
            <Statistic
              title="低专注人数"
              value={stats.lowAttention}
              suffix={`/${stats.totalStudents}`}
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
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chartData}>
                  <defs>
                    <linearGradient id="colorValue" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#1890ff" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="#1890ff" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="time" />
                  <YAxis domain={[0, 10]} />
                  <RechartsTooltip
                    formatter={(value: number) => [`${value.toFixed(1)}分`, '专注度']}
                  />
                  <Area
                    type="monotone"
                    dataKey="value"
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
            title="学生实时专注度"
            extra={
              <Space>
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
