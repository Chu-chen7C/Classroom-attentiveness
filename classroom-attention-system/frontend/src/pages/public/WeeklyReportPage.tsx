import { useEffect, useState } from 'react';
import { Alert, Card, Col, Row, Spin, Statistic, Typography } from 'antd';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip as RechartsTooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { getPublicWeeklyReport, type PublicWeeklyReport } from '../../services/studentPortal';

const { Title, Text, Paragraph } = Typography;

interface Props {
  token: string
}

const WeeklyReportPage = ({ token }: Props) => {
  const [report, setReport] = useState<PublicWeeklyReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await getPublicWeeklyReport(token);
        if (!cancelled) setReport(data);
      } catch (err: any) {
        if (!cancelled) setError(err?.error || '分享链接已失效或已被取消');
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [token]);

  return (
    <div
      style={{
        minHeight: '100vh',
        padding: '40px 16px',
        background: 'linear-gradient(180deg, #f0f9ff 0%, #e8f7ef 100%)',
      }}
    >
      <div style={{ maxWidth: 760, margin: '0 auto' }}>
        <Card style={{ borderRadius: 16 }}>
          {loading && (
            <div style={{ textAlign: 'center', padding: 48 }}>
              <Spin size="large" />
            </div>
          )}
          {!loading && error && (
            <Alert
              type="error"
              showIcon
              message="无法查看这份周报"
              description={error}
            />
          )}
          {!loading && report && (
            <>
              <Title level={3} style={{ marginTop: 0, marginBottom: 4 }}>
                我的课堂周报
              </Title>
              <Text type="secondary">
                {report.displayName} · {report.classroomName} · {report.range}
              </Text>

              <Row gutter={16} style={{ marginTop: 20 }}>
                <Col xs={12} md={6}>
                  <Statistic title="专注时长" value={report.stats.focusMinutes} suffix="分钟" />
                </Col>
                <Col xs={12} md={6}>
                  <Statistic title="互动次数" value={report.stats.interactions} suffix="次" />
                </Col>
                <Col xs={12} md={6}>
                  <Statistic title="答题正确率" value={report.stats.accuracy} suffix="%" />
                </Col>
                <Col xs={12} md={6}>
                  <Statistic title="连续记录" value={report.stats.streakDays} suffix="天" />
                </Col>
              </Row>

              <div style={{ width: '100%', height: 240, marginTop: 24 }}>
                <ResponsiveContainer>
                  <BarChart data={report.daily} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" vertical={false} />
                    <XAxis dataKey="label" fontSize={11} />
                    <YAxis fontSize={11} />
                    <RechartsTooltip formatter={(value) => [`${Number(value)} 分钟`, '专注时长']} />
                    <Bar dataKey="minutes" radius={[4, 4, 0, 0]}>
                      {report.daily.map((item) => (
                        <Cell key={item.label} fill={item.minutes > 0 ? '#52c41a' : '#e6f4ea'} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>

              <Alert
                type="info"
                showIcon
                style={{ marginTop: 16 }}
                message="本周小结"
                description={report.suggestion}
              />

              <Paragraph type="secondary" style={{ fontSize: 12, marginTop: 16, marginBottom: 0 }}>
                {report.privacyNote}
                {report.expiresAt ? ` 链接有效期至 ${report.expiresAt.replace('T', ' ')}。` : ''}
              </Paragraph>
            </>
          )}
        </Card>
        <div style={{ textAlign: 'center', marginTop: 16 }}>
          <Text type="secondary" style={{ fontSize: 12 }}>
            课堂专注度智能分析系统 · 学生端周报
          </Text>
        </div>
      </div>
    </div>
  );
};

export default WeeklyReportPage;
