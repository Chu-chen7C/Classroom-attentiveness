/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Input,
  List,
  Modal,
  Popconfirm,
  Progress,
  Row,
  Space,
  Spin,
  Statistic,
  Switch,
  Tabs,
  Tag,
  Typography,
  message,
} from 'antd';
import {
  BarChartOutlined,
  ClockCircleOutlined,
  DownloadOutlined,
  FireOutlined,
  LikeOutlined,
  SafetyCertificateOutlined,
  TeamOutlined,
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
import { useAttentionScoring } from '../../hooks/useAttentionScoring';
import { QRCodeSVG } from 'qrcode.react';
import {
  changeMyPassword,
  downloadWeeklyCard,
  getMyGrowth,
  getMyInteractions,
  getMyOverview,
  getMySessionDetail,
  getMySessions,
  getMyWeeklyReports,
  getMyWeeklyReportDetail,
  grantMyConsent,
  createWeeklyShare,
  revokeWeeklyShare,
  getWeeklyShareStatus,
  type WeeklyShare,
  type WeeklyReportSummary,
  type WeeklyReportDetail,
  type StudentGrowth,
  type StudentInteractionSummary,
  type StudentOverview,
  type StudentSessionDetail,
  type StudentSessionSummary,
} from '../../services/studentPortal';
import PageSkeleton from '../../components/PageSkeleton';
import EmptyState from '../../components/EmptyState';

const { Title, Text, Paragraph } = Typography;

const LEVEL_META: Record<string, { label: string; color: string }> = {
  high: { label: '状态好', color: 'green' },
  medium: { label: '有起伏', color: 'gold' },
  low: { label: '需调整', color: 'volcano' },
  none: { label: '暂无数据', color: 'default' },
};

const levelColor = (level: string): string => {
  if (level === 'high') return '#52c41a';
  if (level === 'medium') return '#faad14';
  if (level === 'low') return '#fa8c16';
  return '#d9d9d9';
};

const stateColor = (state: string): string => {
  if (!state) return '#bfbfbf';
  if (/(看黑板|抬头)/.test(state)) return '#52c41a';
  if (/(侧看|转头)/.test(state)) return '#faad14';
  if (/(低头|闭眼)/.test(state)) return '#fa8c16';
  return '#bfbfbf';
};

const StudentPortal = () => {
  const { highMin, mediumMin } = useAttentionScoring();

  const [overview, setOverview] = useState<StudentOverview | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(true);
  const [sessions, setSessions] = useState<StudentSessionSummary[] | null>(null);
  const [sessionsLoading, setSessionsLoading] = useState(false);
  const [growth, setGrowth] = useState<StudentGrowth | null>(null);
  const [growthLoading, setGrowthLoading] = useState(false);
  const [interactions, setInteractions] = useState<StudentInteractionSummary | null>(null);
  const [interactionsLoading, setInteractionsLoading] = useState(false);

  const [detail, setDetail] = useState<StudentSessionDetail | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [activeTab, setActiveTab] = useState('today');
  const [cardLoading, setCardLoading] = useState(false);
  const [consentLoading, setConsentLoading] = useState(false);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [oldPassword, setOldPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [passwordLoading, setPasswordLoading] = useState(false);
  const [shareOpen, setShareOpen] = useState(false);
  const [shareLoading, setShareLoading] = useState(false);
  const [shareInfo, setShareInfo] = useState<WeeklyShare | null>(null);
  const [shareViews, setShareViews] = useState(0);
  const [weeklyReports, setWeeklyReports] = useState<WeeklyReportSummary[] | null>(null);
  const [weeklyLoading, setWeeklyLoading] = useState(false);
  const [weeklyDetailOpen, setWeeklyDetailOpen] = useState(false);
  const [weeklyDetailLoading, setWeeklyDetailLoading] = useState(false);
  const [weeklyDetail, setWeeklyDetail] = useState<WeeklyReportDetail | null>(null);
  const shareUrl = shareInfo ? `${window.location.origin}${shareInfo.path}` : '';
  const [compareWithClass, setCompareWithClass] = useState(
    () => localStorage.getItem('studentCompareClass') !== 'off',
  );

  const loadOverview = useCallback(async () => {
    setOverviewLoading(true);
    try {
      setOverview(await getMyOverview());
    } catch (err: any) {
      message.error(err?.error || '加载学习数据失败');
    } finally {
      setOverviewLoading(false);
    }
  }, []);

  const loadSessions = useCallback(async () => {
    setSessionsLoading(true);
    try {
      setSessions(await getMySessions(365, 30));
    } catch (err: any) {
      message.error(err?.error || '加载课堂记录失败');
    } finally {
      setSessionsLoading(false);
    }
  }, []);

  const loadGrowth = useCallback(async () => {
    setGrowthLoading(true);
    try {
      setGrowth(await getMyGrowth(12));
    } catch (err: any) {
      message.error(err?.error || '加载成长数据失败');
    } finally {
      setGrowthLoading(false);
    }
  }, []);

  const loadInteractions = useCallback(async () => {
    setInteractionsLoading(true);
    try {
      setInteractions(await getMyInteractions(30));
    } catch (err: any) {
      message.error(err?.error || '加载互动记录失败');
    } finally {
      setInteractionsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadOverview();
  }, [loadOverview]);

  useEffect(() => {
    if (activeTab === 'sessions' && sessions === null) void loadSessions();
    if (activeTab === 'growth' && growth === null) void loadGrowth();
    if (activeTab === 'interactions' && interactions === null) void loadInteractions();
  }, [activeTab, sessions, growth, interactions, loadSessions, loadGrowth, loadInteractions]);

  const openSession = async (sessionId: string) => {
    setDetailOpen(true);
    setDetailLoading(true);
    setDetail(null);
    try {
      setDetail(await getMySessionDetail(sessionId));
    } catch (err: any) {
      message.error(err?.error || '加载课堂详情失败');
      setDetailOpen(false);
    } finally {
      setDetailLoading(false);
    }
  };

  const handleDownloadCard = async () => {
    setCardLoading(true);
    try {
      await downloadWeeklyCard();
      message.success('周报图片已生成，可保存或分享');
    } catch (err: any) {
      message.error(err?.message || '生成周报失败');
    } finally {
      setCardLoading(false);
    }
  };

  const handleGrantConsent = async () => {
    setConsentLoading(true);
    try {
      await grantMyConsent();
      message.success('已记录你的同意');
      await loadOverview();
    } catch (err: any) {
      message.error(err?.error || '操作失败');
    } finally {
      setConsentLoading(false);
    }
  };

  const loadWeeklyReports = useCallback(async () => {
    setWeeklyLoading(true);
    try {
      setWeeklyReports(await getMyWeeklyReports(8));
    } catch (err: any) {
      message.error(err?.error || '加载历史周报失败');
    } finally {
      setWeeklyLoading(false);
    }
  }, []);

  const openWeeklyDetail = async (weekStart: string) => {
    setWeeklyDetailOpen(true);
    setWeeklyDetailLoading(true);
    setWeeklyDetail(null);
    try {
      setWeeklyDetail(await getMyWeeklyReportDetail(weekStart));
    } catch (err: any) {
      message.error(err?.error || '加载周报详情失败');
      setWeeklyDetailOpen(false);
    } finally {
      setWeeklyDetailLoading(false);
    }
  };

  const handleCreateShare = async () => {
    setShareLoading(true);
    try {
      const share = await createWeeklyShare();
      setShareInfo(share);
      setShareViews(0);
      setShareOpen(true);
    } catch (err: any) {
      message.error(err?.error || '生成分享链接失败');
    } finally {
      setShareLoading(false);
    }
  };

  const handleCopyShare = async () => {
    if (!shareUrl) return;
    try {
      await navigator.clipboard.writeText(shareUrl);
      message.success('分享链接已复制');
    } catch {
      message.warning('复制失败，请手动选择链接复制');
    }
  };

  const handleRevokeShare = async () => {
    if (!shareInfo) return;
    setShareLoading(true);
    try {
      await revokeWeeklyShare(shareInfo.token);
      message.success('已停止分享');
      setShareOpen(false);
      setShareInfo(null);
    } catch (err: any) {
      message.error(err?.error || '停止分享失败');
    } finally {
      setShareLoading(false);
    }
  };

  const handleRefreshShareViews = async () => {
    if (!shareInfo) return;
    try {
      const status = await getWeeklyShareStatus(shareInfo.token);
      setShareViews(status.viewCount);
    } catch (err: any) {
      message.error(err?.error || '刷新访问次数失败');
    }
  };

  const handleCopyShareText = async () => {
    if (!shareUrl) return;
    const minutes = growth?.current?.focusMinutes ?? 0;
    const streak = growth?.streakDays ?? overview?.streakDays ?? 0;
    const text = `我在课堂专注度系统本周专注 ${minutes} 分钟，连续 ${streak} 天有课堂记录。我的课堂周报：${shareUrl}`;
    try {
      await navigator.clipboard.writeText(text);
      message.success('分享文案已复制');
    } catch {
      message.warning('复制失败，请手动复制链接');
    }
  };

  const handleChangePassword = async () => {
    if (newPassword.length < 8) {
      message.warning('新密码至少 8 位');
      return;
    }
    setPasswordLoading(true);
    try {
      await changeMyPassword(oldPassword, newPassword);
      message.success('密码已更新');
      setPasswordOpen(false);
      setOldPassword('');
      setNewPassword('');
      await loadOverview();
    } catch (err: any) {
      message.error(err?.error || '修改密码失败');
    } finally {
      setPasswordLoading(false);
    }
  };

  const renderMiniChart = (
    data: { label: string; score: number | null; level: string }[],
    height = 160,
  ) => (
    <div style={{ width: '100%', height }}>
      <ResponsiveContainer>
        <BarChart data={data} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
          <CartesianGrid strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="label" interval="preserveStartEnd" fontSize={11} />
          <YAxis domain={[0, 10]} fontSize={11} />
          <RechartsTooltip
            formatter={(value) => [value == null ? '未采集' : `${Number(value).toFixed(1)} 分`, '专注度']}
          />
          <ReferenceLine y={highMin} stroke="#52c41a" strokeDasharray="3 3" />
          <ReferenceLine y={mediumMin} stroke="#faad14" strokeDasharray="3 3" />
          <Bar dataKey="score" radius={[3, 3, 0, 0]}>
            {data.map((item, index) => (
              <Cell key={`${item.label}-${index}`} fill={levelColor(item.level)} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );

  const todayContent = (
    <Spin spinning={overviewLoading}>
      {!overview ? (
        <EmptyState
          title="还没有你的学习数据"
          description="先在「我的课堂」看看最近的课程记录；没有记录时请联系老师确认监控是否开启。"
          actionText="查看我的课堂"
          onAction={() => setActiveTab('sessions')}
        />
      ) : (
        <Space direction="vertical" size={16} style={{ width: '100%' }}>
          <Card>
            <Title level={4} style={{ marginTop: 0 }}>
              你好，{overview.student.name}
            </Title>
            <Text type="secondary">{overview.student.classroomName}</Text>
            <Row gutter={16} style={{ marginTop: 16 }}>
              <Col xs={8}>
                <Statistic
                  title="今日专注"
                  value={overview.today.focusMinutes}
                  suffix="分钟"
                  prefix={<ClockCircleOutlined />}
                />
              </Col>
              <Col xs={8}>
                <Statistic
                  title="今日互动"
                  value={overview.today.interactions}
                  suffix="次"
                  prefix={<LikeOutlined />}
                />
              </Col>
              <Col xs={8}>
                <Statistic
                  title="连续记录"
                  value={overview.streakDays}
                  suffix="天"
                  prefix={<FireOutlined />}
                />
              </Col>
            </Row>
          </Card>

          <Card
            title={
              <Space>
                最近一节课
                {overview.latestSession && (
                  <Tag color={LEVEL_META[overview.latestSession.level]?.color}>
                    {LEVEL_META[overview.latestSession.level]?.label}
                  </Tag>
                )}
              </Space>
            }
            extra={
              <Text type="secondary" style={{ fontSize: 12 }}>
                {overview.latestSession?.date}
              </Text>
            }
          >
            {overview.latestSession ? (
              <Space direction="vertical" size={12} style={{ width: '100%' }}>
                <Row gutter={16}>
                  <Col xs={8}>
                    <Statistic
                      title="平均专注"
                      value={overview.latestSession.avgScore ?? '—'}
                      precision={overview.latestSession.avgScore != null ? 2 : undefined}
                      suffix="/10"
                    />
                  </Col>
                  <Col xs={8}>
                    <Statistic
                      title="专注时长"
                      value={overview.latestSession.focusMinutes}
                      suffix="分钟"
                    />
                  </Col>
                  <Col xs={8}>
                    <Statistic
                      title="识别覆盖"
                      value={Math.round(overview.latestSession.coverageRate * 100)}
                      suffix="%"
                    />
                  </Col>
                </Row>
                {renderMiniChart(overview.timeline)}
                <Alert
                  type="info"
                  showIcon
                  message="给你的小建议"
                  description={overview.suggestion}
                />
                <Button
                  type="link"
                  icon={<BarChartOutlined />}
                  onClick={() => void openSession(overview.latestSession!.sessionId)}
                >
                  查看这节课的详情
                </Button>
              </Space>
            ) : (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="还没有课堂记录" />
            )}
          </Card>

          {overview.nextCourse && (
            <Card title="下一节课">
              <Space direction="vertical" size={2}>
                <Text strong>{overview.nextCourse.courseName}</Text>
                <Text type="secondary">
                  {overview.nextCourse.weekdayLabel} 第 {overview.nextCourse.sectionStart}
                  {overview.nextCourse.sectionEnd > overview.nextCourse.sectionStart
                    ? `–${overview.nextCourse.sectionEnd}`
                    : ''}{' '}
                  节 · {overview.nextCourse.startAt}
                  {overview.nextCourse.location ? ` · ${overview.nextCourse.location}` : ''}
                </Text>
              </Space>
            </Card>
          )}
        </Space>
      )}
    </Spin>
  );

  const sessionsContent = (
    <Spin spinning={sessionsLoading}>
      {(sessions ?? []).length === 0 ? (
        <Empty description="还没有课堂记录" />
      ) : (
        <List
          dataSource={sessions ?? []}
          renderItem={(item) => (
            <List.Item>
              <Card
                hoverable
                style={{ width: '100%' }}
                onClick={() => void openSession(item.sessionId)}
              >
                <Row gutter={16} align="middle">
                  <Col xs={24} sm={8}>
                    <Text strong>{item.date}</Text>
                    <div>
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {item.startTime?.slice(11, 16)} 开始 · 共 {item.durationMinutes} 分钟
                      </Text>
                    </div>
                  </Col>
                  <Col xs={8} sm={5}>
                    <Statistic
                      title="平均"
                      value={item.avgScore ?? '—'}
                      precision={item.avgScore != null ? 2 : undefined}
                    />
                  </Col>
                  <Col xs={8} sm={5}>
                    <Statistic title="专注" value={item.focusMinutes} suffix="分钟" />
                  </Col>
                  <Col xs={8} sm={6}>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      识别覆盖 {Math.round(item.coverageRate * 100)}%
                    </Text>
                    <Progress
                      percent={Math.round(item.coverageRate * 100)}
                      showInfo={false}
                      size="small"
                      strokeColor="#52c41a"
                    />
                  </Col>
                </Row>
              </Card>
            </List.Item>
          )}
        />
      )}
    </Spin>
  );

  const growthContent = (
    <Spin spinning={growthLoading}>
      {!growth ? (
        <Empty description="暂无成长数据" />
      ) : (
        <Space direction="vertical" size={16} style={{ width: '100%' }}>
          <Row gutter={16}>
            <Col xs={8}>
              <Card>
                <Statistic title="本周专注" value={growth.current.focusMinutes ?? 0} suffix="分钟" />
              </Card>
            </Col>
            <Col xs={8}>
              <Card>
                <Statistic
                  title="比上周"
                  value={growth.deltaMinutes}
                  suffix="分钟"
                  valueStyle={{ color: growth.deltaMinutes >= 0 ? '#52c41a' : '#fa8c16' }}
                />
              </Card>
            </Col>
            <Col xs={8}>
              <Card>
                <Statistic title="连续记录" value={growth.streakDays} suffix="天" />
              </Card>
            </Col>
          </Row>
          <Card
            title="近 12 周专注时长"
            extra={
              <Space>
                <Button
                  loading={shareLoading}
                  onClick={() => void handleCreateShare()}
                >
                  分享周报
                </Button>
                <Button
                  icon={<DownloadOutlined />}
                  loading={cardLoading}
                  onClick={() => void handleDownloadCard()}
                >
                  生成周报图片
                </Button>
              </Space>
            }
          >
            <div style={{ width: '100%', height: 220 }}>
              <ResponsiveContainer>
                <LineChart data={growth.weeks} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="label" fontSize={11} />
                  <YAxis fontSize={11} />
                  <RechartsTooltip
                    formatter={(value) => [`${Number(value)} 分钟`, '专注时长']}
                  />
                  <Line
                    type="monotone"
                    dataKey="focusMinutes"
                    stroke="#52c41a"
                    strokeWidth={2}
                    dot={{ r: 3 }}
                    connectNulls
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </Card>
          <Alert
            type="info"
            showIcon
            message="怎么看这份成长数据"
            description="专注时长来自课堂采集，识别不到你的时段不会计入。看趋势比看单次分数更有意义。"
          />
          <Card
            title="历史周报"
            extra={
              <Button size="small" loading={weeklyLoading} onClick={() => void loadWeeklyReports()}>
                刷新
              </Button>
            }
          >
            <Spin spinning={weeklyLoading}>
              {(weeklyReports ?? []).length === 0 ? (
                <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="还没有历史周报" />
              ) : (
                <List
                  dataSource={weeklyReports ?? []}
                  renderItem={(item) => (
                    <List.Item
                      actions={[
                        <Button
                          key="view"
                          size="small"
                          onClick={() => void openWeeklyDetail(item.weekStart)}
                        >
                          查看
                        </Button>,
                      ]}
                    >
                      <List.Item.Meta
                        title={
                          <Space>
                            <Text strong>{item.label}</Text>
                            <Tag color={item.focusMinutes > 0 ? 'green' : 'default'}>
                              {item.focusMinutes} 分钟
                            </Tag>
                          </Space>
                        }
                        description={
                          <Text type="secondary" style={{ fontSize: 12 }}>
                            {item.weekStart} ~ {item.weekEnd} · 平均 {item.avgScore ?? '—'} 分 · 互动{' '}
                            {item.interactions} 次
                          </Text>
                        }
                      />
                    </List.Item>
                  )}
                />
              )}
            </Spin>
          </Card>
        </Space>
      )}
    </Spin>
  );

  const interactionsContent = (
    <Spin spinning={interactionsLoading}>
      {!interactions ? (
        <Empty description="暂无互动数据" />
      ) : (
        <Space direction="vertical" size={16} style={{ width: '100%' }}>
          <Row gutter={16}>
            <Col xs={8}>
              <Card>
                <Statistic title="累计互动分" value={interactions.totalScore} />
              </Card>
            </Col>
            <Col xs={8}>
              <Card>
                <Statistic title="答题数" value={interactions.answered} suffix="题" />
              </Card>
            </Col>
            <Col xs={8}>
              <Card>
                <Statistic title="正确率" value={interactions.accuracy} suffix="%" />
              </Card>
            </Col>
          </Row>
          <Card title="最近互动">
            {interactions.items.length === 0 ? (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="还没有课堂互动记录" />
            ) : (
              <List
                dataSource={interactions.items}
                renderItem={(item) => (
                  <List.Item>
                    <Space direction="vertical" size={2} style={{ width: '100%' }}>
                      <Space style={{ width: '100%', justifyContent: 'space-between' }}>
                        <Text>{item.stem}</Text>
                        {item.type === 'poll' ? (
                          <Tag>投票</Tag>
                        ) : item.isCorrect ? (
                          <Tag color="green">+{item.score}</Tag>
                        ) : (
                          <Tag color="default">已作答</Tag>
                        )}
                      </Space>
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {item.title} · {item.date}
                      </Text>
                    </Space>
                  </List.Item>
                )}
              />
            )}
          </Card>
        </Space>
      )}
    </Spin>
  );

  const profileContent = overview ? (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card title="我的信息">
        <Space size={24} wrap>
          <Text>姓名：{overview.student.name}</Text>
          <Text>学号：{overview.student.number}</Text>
          <Text>班级：{overview.student.classroomName}</Text>
        </Space>
      </Card>
      <Card title={<Space><SafetyCertificateOutlined />摄像头与数据使用</Space>}>
        <Space direction="vertical" size={8} style={{ width: '100%' }}>
          <Space>
            <Text>同意状态：</Text>
            {overview.consent?.granted ? (
              <Tag color="green">已同意</Tag>
            ) : (
              <Tag color="orange">待确认</Tag>
            )}
            {overview.consent?.grantedAt && (
              <Text type="secondary">{overview.consent.grantedAt}</Text>
            )}
          </Space>
          <Text type="secondary">
            课堂摄像头仅用于生成专注度统计，不保存原始图像；数据仅本人与任课教师可见。
          </Text>
          {!overview.consent?.granted && (
            <Popconfirm
              title="确认已了解上述说明？"
              okText="确认"
              cancelText="取消"
              onConfirm={() => void handleGrantConsent()}
            >
              <Button type="primary" loading={consentLoading}>
                我已了解并同意
              </Button>
            </Popconfirm>
          )}
        </Space>
      </Card>
      <Card
        title="账号安全"
        extra={<Button onClick={() => setPasswordOpen(true)}>修改密码</Button>}
      >
        <Text type="secondary">建议定期修改密码，不要将账号借给他人使用。</Text>
      </Card>
      <Card title={<Space><SafetyCertificateOutlined />数据与隐私</Space>}>
        <Paragraph>
          <Text strong>采集了什么：</Text>课堂上的专注状态、头部姿态与课堂互动记录。
        </Paragraph>
        <Paragraph>
          <Text strong>没有采集什么：</Text>不保存原始人脸图像，只保存特征值与统计结果。
        </Paragraph>
        <Paragraph>
          <Text strong>谁能看到：</Text>教师可以看到班级汇总与你本人的统计；其他同学看不到你的数据。
        </Paragraph>
        <Space align="center">
          <Switch
            checked={compareWithClass}
            onChange={(checked) => {
              setCompareWithClass(checked);
              localStorage.setItem('studentCompareClass', checked ? 'on' : 'off');
            }}
          />
          <Text>在课堂详情中显示班级平均分作参考</Text>
        </Space>
      </Card>
      <Card title={<Space><TeamOutlined />说明</Space>}>
        <Text type="secondary">
          专注数据仅用于帮助你了解自己的课堂状态，不作为任何评价依据。如果发现识别覆盖偏低，可以联系老师调整座位或重新录入人脸。
        </Text>
      </Card>
    </Space>
  ) : (
    <Empty description="暂无个人信息" />
  );

  useEffect(() => {
    if (activeTab === 'growth' && weeklyReports === null) void loadWeeklyReports();
  }, [activeTab, weeklyReports, loadWeeklyReports]);

  if (overviewLoading && !overview) {
    return <PageSkeleton rows={5} cards={2} />;
  }

  return (
    <div style={{ maxWidth: 1080, margin: '0 auto' }}>
      {overview?.mustChangePassword && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 16 }}
          message="请先修改初始密码"
          description="你正在使用教师设置的初始密码，为了账号安全，请设置一个新密码。"
          action={
            <Button size="small" onClick={() => setPasswordOpen(true)}>
              去修改
            </Button>
          }
        />
      )}
      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        items={[
          { key: 'today', label: '今日', children: todayContent },
          { key: 'sessions', label: '我的课堂', children: sessionsContent },
          { key: 'growth', label: '成长', children: growthContent },
          { key: 'interactions', label: '互动', children: interactionsContent },
          { key: 'profile', label: '我的', children: profileContent },
        ]}
      />

      <Modal
        open={detailOpen}
        onCancel={() => setDetailOpen(false)}
        footer={null}
        width={860}
        title={detail ? `${detail.session.date} 课堂详情` : '课堂详情'}
      >
        <Spin spinning={detailLoading}>
          {detail && (
            <Space direction="vertical" size={14} style={{ width: '100%' }}>
              <Row gutter={16}>
                <Col xs={8}>
                  <Statistic
                    title="平均专注"
                    value={detail.session.avgScore ?? '—'}
                    precision={detail.session.avgScore != null ? 2 : undefined}
                    suffix="/10"
                  />
                </Col>
                <Col xs={8}>
                  <Statistic
                    title="专注时长"
                    value={detail.session.focusMinutes}
                    suffix={`/ ${detail.session.durationMinutes} 分钟`}
                  />
                </Col>
                <Col xs={8}>
                  <Statistic
                    title="识别覆盖"
                    value={Math.round(detail.session.coverageRate * 100)}
                    suffix="%"
                  />
                </Col>
              </Row>

              {compareWithClass && detail.classAvg != null && (
                <Alert
                  type="info"
                  showIcon
                  message={`这节课班级平均 ${detail.classAvg} 分，你 ${detail.session.avgScore ?? '—'} 分`}
                />
              )}

              {renderMiniChart(detail.series, 200)}

              <Card size="small" title="状态构成">
                <Space direction="vertical" size={8} style={{ width: '100%' }}>
                  {detail.composition.length === 0 && <Text type="secondary">暂无状态数据</Text>}
                  {detail.composition.map((item) => (
                    <div key={item.state}>
                      <Space style={{ width: '100%', justifyContent: 'space-between' }}>
                        <Text style={{ fontSize: 13 }}>{item.state}</Text>
                        <Text type="secondary" style={{ fontSize: 12 }}>
                          {item.minutes} 分钟
                        </Text>
                      </Space>
                      <Progress
                        percent={Math.round(item.ratio * 100)}
                        showInfo={false}
                        size="small"
                        strokeColor={stateColor(item.state)}
                      />
                    </div>
                  ))}
                </Space>
              </Card>

              <Card size="small" title="这节课的互动">
                {detail.interactions.length === 0 ? (
                  <Text type="secondary">这节课没有互动记录</Text>
                ) : (
                  <List
                    size="small"
                    dataSource={detail.interactions}
                    renderItem={(item) => (
                      <List.Item>
                        <Space style={{ width: '100%', justifyContent: 'space-between' }}>
                          <Text style={{ fontSize: 13 }}>{item.stem}</Text>
                          {item.type === 'poll' ? (
                            <Tag>投票</Tag>
                          ) : item.isCorrect ? (
                            <Tag color="green">答对 +{item.score}</Tag>
                          ) : (
                            <Tag>已作答</Tag>
                          )}
                        </Space>
                      </List.Item>
                    )}
                  />
                )}
              </Card>

              <Text type="secondary" style={{ fontSize: 12 }}>
                未识别到你的时段不计入专注统计；数据仅用于自我了解。
              </Text>
            </Space>
          )}
        </Spin>
      </Modal>

      <Modal
        title="修改密码"
        open={passwordOpen}
        onCancel={() => setPasswordOpen(false)}
        onOk={() => void handleChangePassword()}
        confirmLoading={passwordLoading}
        okText="保存"
        cancelText="取消"
      >
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Input.Password
            placeholder="当前密码"
            value={oldPassword}
            onChange={(e) => setOldPassword(e.target.value)}
          />
          <Input.Password
            placeholder="新密码（至少 8 位）"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
          />
        </Space>
      </Modal>

      <Modal
        title="分享周报"
        open={shareOpen}
        onCancel={() => setShareOpen(false)}
        footer={[
          <Button key="revoke" danger loading={shareLoading} onClick={() => void handleRevokeShare()}>
            停止分享
          </Button>,
          <Button key="close" type="primary" onClick={() => setShareOpen(false)}>
            关闭
          </Button>,
        ]}
      >
        {shareInfo && (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Alert
              type="info"
              showIcon
              message="公开页只展示脱敏后的本班周报，不含学号、人脸图像或其他同学数据。"
            />
            <div style={{ textAlign: 'center' }}>
              <QRCodeSVG value={shareUrl} size={160} />
              <div>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  手机扫码查看
                </Text>
              </div>
            </div>
            <Input
              readOnly
              value={shareUrl}
              addonAfter={
                <Button size="small" onClick={() => void handleCopyShare()}>
                  复制
                </Button>
              }
            />
            <Space wrap>
              <Button size="small" onClick={() => void handleCopyShareText()}>
                复制分享文案
              </Button>
              <Button size="small" onClick={() => void handleRefreshShareViews()}>
                刷新访问数
              </Button>
              <Text type="secondary" style={{ fontSize: 12 }}>
                已访问 {shareViews} 次
              </Text>
            </Space>
            <Text type="secondary" style={{ fontSize: 12 }}>
              链接 {shareInfo.days} 天内有效，有效期至 {shareInfo.expiresAt.replace('T', ' ')}；可随时停止分享。
            </Text>
          </Space>
        )}
      </Modal>

      <Modal
        title={weeklyDetail ? `周报 · ${weeklyDetail.label}` : '周报详情'}
        open={weeklyDetailOpen}
        onCancel={() => setWeeklyDetailOpen(false)}
        footer={null}
        width={760}
      >
        <Spin spinning={weeklyDetailLoading}>
          {weeklyDetail && (
            <Space direction="vertical" size={14} style={{ width: '100%' }}>
              <Row gutter={16}>
                <Col xs={12} md={6}>
                  <Statistic title="专注时长" value={weeklyDetail.stats.focusMinutes} suffix="分钟" />
                </Col>
                <Col xs={12} md={6}>
                  <Statistic
                    title="平均专注"
                    value={weeklyDetail.stats.avgScore ?? '—'}
                    precision={weeklyDetail.stats.avgScore != null ? 2 : undefined}
                  />
                </Col>
                <Col xs={12} md={6}>
                  <Statistic title="互动" value={weeklyDetail.stats.interactions} suffix="次" />
                </Col>
                <Col xs={12} md={6}>
                  <Statistic title="正确率" value={weeklyDetail.stats.accuracy} suffix="%" />
                </Col>
              </Row>
              {renderMiniChart(
                weeklyDetail.daily.map((day) => ({
                  label: day.label,
                  score: day.avgScore,
                  level:
                    day.avgScore == null
                      ? 'none'
                      : day.avgScore >= highMin
                        ? 'high'
                        : day.avgScore >= mediumMin
                          ? 'medium'
                          : 'low',
                })),
                200,
              )}
              <Alert type="info" showIcon message="本周小结" description={weeklyDetail.suggestion} />
              <Text type="secondary" style={{ fontSize: 12 }}>
                对比上一周：{weeklyDetail.deltaMinutes >= 0 ? '+' : ''}
                {weeklyDetail.deltaMinutes} 分钟
              </Text>
            </Space>
          )}
        </Spin>
      </Modal>
    </div>
  );
};

export default StudentPortal;
