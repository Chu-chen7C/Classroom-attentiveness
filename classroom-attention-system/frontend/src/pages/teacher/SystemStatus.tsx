import { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Card, Col, Descriptions, Row, Space, Statistic, Typography, message } from 'antd';
import { CloudServerOutlined, ReloadOutlined } from '@ant-design/icons';
import { getSystemMetrics, type SystemMetrics } from '../../services/system';

const formatUptime = (seconds: number) => {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  return `${hours} 小时 ${minutes} 分钟`;
};

const SystemStatus = () => {
  const [metrics, setMetrics] = useState<SystemMetrics | null>(null);
  const [loading, setLoading] = useState(false);
  const [lastError, setLastError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setMetrics(await getSystemMetrics());
      setLastError(null);
    } catch (err: any) {
      setLastError(err?.error || '加载运行状态失败');
      message.error(err?.error || '加载运行状态失败');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => {
      if (!document.hidden) void load();
    }, 10000);
    return () => window.clearInterval(timer);
  }, [load]);

  const runtime = metrics?.runtime;
  const pool = metrics?.database;

  return (
    <div>
      <Card
        title={
          <Space>
            <CloudServerOutlined />
            系统运行状态
          </Space>
        }
        extra={
          <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void load()}>
            刷新
          </Button>
        }
      >
        <Typography.Paragraph type="secondary">
          实时推理与数据库连接池指标，每 10 秒自动刷新；用于排查监控卡顿、识别延迟与连接耗尽。
        </Typography.Paragraph>

        {lastError && <Alert type="error" showIcon message={lastError} style={{ marginBottom: 16 }} />}

        {runtime && (
          <>
            <Row gutter={16} style={{ marginBottom: 16 }}>
              <Col xs={12} md={6}>
                <Card size="small">
                  <Statistic title="最近 60 秒 FPS" value={runtime.fps60s} precision={2} />
                </Card>
              </Col>
              <Col xs={12} md={6}>
                <Card size="small">
                  <Statistic
                    title="平均分析耗时"
                    value={runtime.inferenceAvgMs ?? '—'}
                    suffix="ms"
                    precision={runtime.inferenceAvgMs != null ? 1 : undefined}
                  />
                </Card>
              </Col>
              <Col xs={12} md={6}>
                <Card size="small">
                  <Statistic title="分析错误帧" value={runtime.framesError} />
                </Card>
              </Col>
              <Col xs={12} md={6}>
                <Card size="small">
                  <Statistic title="忙碌跳过帧" value={runtime.framesBusy} />
                </Card>
              </Col>
            </Row>

            <Descriptions bordered size="small" column={{ xs: 1, md: 2 }}>
              <Descriptions.Item label="已分析帧数">{runtime.framesTotal}</Descriptions.Item>
              <Descriptions.Item label="写入 BehaviorDetail">{runtime.persistBehaviorRows} 行</Descriptions.Item>
              <Descriptions.Item label="最长分析耗时">
                {runtime.inferenceMaxMs != null ? `${runtime.inferenceMaxMs} ms` : '—'}
              </Descriptions.Item>
              <Descriptions.Item label="运行时长">{formatUptime(runtime.uptimeSeconds)}</Descriptions.Item>
              <Descriptions.Item label="最后一帧时间">{runtime.lastFrameAt?.replace('T', ' ') || '—'}</Descriptions.Item>
              <Descriptions.Item label="最后持久化时间">
                {runtime.lastPersistAt?.replace('T', ' ') || '—'}
              </Descriptions.Item>
              <Descriptions.Item label="最近错误" span={2}>
                {runtime.lastError || '无'}
              </Descriptions.Item>
            </Descriptions>
          </>
        )}

        {pool && (
          <Card size="small" title="数据库连接池" style={{ marginTop: 16 }}>
            <Row gutter={16}>
              <Col xs={8}>
                <Statistic title="活跃连接" value={pool.active_connections} />
              </Col>
              <Col xs={8}>
                <Statistic title="空闲连接" value={pool.pool_size} />
              </Col>
              <Col xs={8}>
                <Statistic title="连接上限" value={pool.max_size} />
              </Col>
            </Row>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              进程 PID {metrics?.process.pid} · 线程数 {metrics?.process.threads}
            </Typography.Text>
          </Card>
        )}
      </Card>
    </div>
  );
};

export default SystemStatus;
