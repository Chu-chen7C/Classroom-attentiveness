import { useEffect, useMemo, useState } from 'react';
import {
  Card,
  Button,
  DatePicker,
  Select,
  Form,
  Radio,
  Space,
  Tag,
  Row,
  Col,
  Typography,
  Steps,
  Result,
  message,
} from 'antd';
import {
  DownloadOutlined,
  CalendarOutlined,
  FileTextOutlined,
  BarChartOutlined,
  ArrowRightOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { getClassrooms, type Classroom } from '../../services/classroom';

const { RangePicker } = DatePicker;
const { Title, Text } = Typography;

function getApiBase(path: string): string {
  if (import.meta.env.DEV) return `/api${path}`;
  return `${import.meta.env.VITE_API_URL || 'http://localhost:5000'}${path}`;
}

function resolveDateRange(
  reportType: 'single' | 'weekly' | 'monthly',
  dateRange: [dayjs.Dayjs, dayjs.Dayjs] | null,
): [dayjs.Dayjs, dayjs.Dayjs] | null {
  if (reportType === 'single') return null;
  if (dateRange) return dateRange;
  const end = dayjs().endOf('day');
  if (reportType === 'weekly') {
    return [end.subtract(6, 'day').startOf('day'), end];
  }
  return [end.subtract(29, 'day').startOf('day'), end];
}

const ReportExport = () => {
  const [currentStep, setCurrentStep] = useState(0);
  const [reportType, setReportType] = useState<'single' | 'weekly' | 'monthly'>('single');
  const [selectedClass, setSelectedClass] = useState<string>('');
  const [dateRange, setDateRange] = useState<[dayjs.Dayjs, dayjs.Dayjs] | null>(null);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isComplete, setIsComplete] = useState(false);
  const [classrooms, setClassrooms] = useState<Classroom[]>([]);
  const [reportBlob, setReportBlob] = useState<Blob | null>(null);
  const [reportFilename, setReportFilename] = useState('课堂优化报告.xlsx');

  useEffect(() => {
    const loadClassrooms = async () => {
      try {
        const data = await getClassrooms();
        setClassrooms(data);
        if (data.length > 0) {
          setSelectedClass(data[0].id);
        }
      } catch {
        message.error('加载班级失败');
      }
    };
    loadClassrooms();
  }, []);

  const classroomOptions = useMemo(
    () =>
      classrooms.map((item) => ({
        value: item.id,
        label: item.name,
      })),
    [classrooms],
  );

  const effectiveDateRange = useMemo(
    () => resolveDateRange(reportType, dateRange),
    [reportType, dateRange],
  );

  const steps = [
    { title: '选择报告类型', icon: <FileTextOutlined /> },
    { title: '选择课堂', icon: <CalendarOutlined /> },
    { title: '生成报告', icon: <BarChartOutlined /> },
  ];

  const buildExportUrl = (classId: string, range: [dayjs.Dayjs, dayjs.Dayjs] | null) => {
    const params = new URLSearchParams();
    if (range) {
      params.append('startDate', range[0].format('YYYY-MM-DD'));
      params.append('endDate', range[1].format('YYYY-MM-DD'));
    }
    const qs = params.toString();
    return getApiBase(`/classrooms/${classId}/report/export${qs ? `?${qs}` : ''}`);
  };

  const handleGenerate = async () => {
    if (!selectedClass) {
      message.warning('请先选择班级');
      return;
    }

    const range = effectiveDateRange;
    setIsGenerating(true);
    setIsComplete(false);
    setReportBlob(null);

    try {
      const resp = await fetch(buildExportUrl(selectedClass, range), {
        credentials: 'include',
      });
      if (!resp.ok) {
        let errMsg = '报告生成失败';
        try {
          const err = await resp.json();
          errMsg = err.error || errMsg;
        } catch {
          /* ignore */
        }
        throw new Error(errMsg);
      }

      const blob = await resp.blob();
      if (blob.size === 0) {
        throw new Error('报告内容为空');
      }

      let filename = `课堂优化报告_${selectedClass}.xlsx`;
      const disposition = resp.headers.get('Content-Disposition');
      if (disposition) {
        const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
        const plainMatch = disposition.match(/filename="?([^";]+)"?/i);
        if (utf8Match?.[1]) {
          filename = decodeURIComponent(utf8Match[1]);
        } else if (plainMatch?.[1]) {
          filename = plainMatch[1];
        }
      }

      setReportBlob(blob);
      setReportFilename(filename);
      setIsComplete(true);
      setCurrentStep(2);
      message.success('报告已生成，可以下载');
    } catch (err: any) {
      message.error(err?.message || '报告生成失败');
    } finally {
      setIsGenerating(false);
    }
  };

  const handleDownload = () => {
    if (!reportBlob) {
      message.warning('请先生成报告');
      return;
    }
    const url = window.URL.createObjectURL(reportBlob);
    const a = document.createElement('a');
    a.href = url;
    a.download = reportFilename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
    message.success('报告导出成功');
  };

  const renderStepContent = () => {
    switch (currentStep) {
    case 0:
      return (
        <Card title="选择报告类型" style={{ marginTop: 24 }}>
          <Radio.Group
            value={reportType}
            onChange={(e) => setReportType(e.target.value)}
            style={{ width: '100%' }}
          >
            <Space direction="vertical" size={16} style={{ width: '100%' }}>
              <Radio value="single">
                <Card size="small" style={{ width: 400, marginLeft: 8 }} styles={{ body: { padding: 12 } }}>
                  <Space>
                    <FileTextOutlined style={{ fontSize: 24, color: '#1890ff' }} />
                    <div>
                      <div style={{ fontWeight: 600 }}>单课堂报告</div>
                      <div style={{ color: '#666', fontSize: 12 }}>导出该班级全部历史监控数据</div>
                    </div>
                  </Space>
                </Card>
              </Radio>
              <Radio value="weekly">
                <Card size="small" style={{ width: 400, marginLeft: 8 }} styles={{ body: { padding: 12 } }}>
                  <Space>
                    <CalendarOutlined style={{ fontSize: 24, color: '#52c41a' }} />
                    <div>
                      <div style={{ fontWeight: 600 }}>周度报告</div>
                      <div style={{ color: '#666', fontSize: 12 }}>默认汇总最近 7 天，可自定义范围</div>
                    </div>
                  </Space>
                </Card>
              </Radio>
              <Radio value="monthly">
                <Card size="small" style={{ width: 400, marginLeft: 8 }} styles={{ body: { padding: 12 } }}>
                  <Space>
                    <BarChartOutlined style={{ fontSize: 24, color: '#722ed1' }} />
                    <div>
                      <div style={{ fontWeight: 600 }}>月度报告</div>
                      <div style={{ color: '#666', fontSize: 12 }}>默认汇总最近 30 天，可自定义范围</div>
                    </div>
                  </Space>
                </Card>
              </Radio>
            </Space>
          </Radio.Group>
          <div style={{ marginTop: 24, textAlign: 'right' }}>
            <Button type="primary" onClick={() => setCurrentStep(1)}>
              下一步 <ArrowRightOutlined />
            </Button>
          </div>
        </Card>
      );
    case 1:
      return (
        <Card title="选择课堂" style={{ marginTop: 24 }}>
          <Form layout="vertical">
            <Form.Item label="选择班级">
              <Select
                placeholder="请选择要生成报告的班级"
                style={{ width: 400 }}
                value={selectedClass}
                onChange={setSelectedClass}
                options={classroomOptions}
              />
            </Form.Item>
            {reportType !== 'single' && (
              <Form.Item
                label="选择时间范围"
                extra={!dateRange ? '未选择时将使用默认时间范围' : undefined}
              >
                <RangePicker
                  style={{ width: 400 }}
                  value={dateRange}
                  onChange={(dates) => setDateRange(dates as [dayjs.Dayjs, dayjs.Dayjs] | null)}
                />
              </Form.Item>
            )}
          </Form>
          <div style={{ marginTop: 24, display: 'flex', justifyContent: 'space-between' }}>
            <Button onClick={() => setCurrentStep(0)}>上一步</Button>
            <Button
              type="primary"
              onClick={handleGenerate}
              loading={isGenerating}
              disabled={!selectedClass}
            >
              生成报告
            </Button>
          </div>
        </Card>
      );
    case 2:
      if (isComplete) {
        return (
          <div style={{ marginTop: 24 }}>
            <Result
              status="success"
              title="报告生成成功！"
              subTitle="Excel 报告已就绪，含可视化图表，可直接下载"
              extra={[
                <Button
                  key="download"
                  type="primary"
                  icon={<DownloadOutlined />}
                  size="large"
                  onClick={handleDownload}
                >
                  下载报告
                </Button>,
              ]}
            />

            <Card title="导出配置" style={{ marginTop: 24 }}>
              <div style={{ padding: 24, backgroundColor: '#fafafa', borderRadius: 8 }}>
                <div style={{ textAlign: 'center', marginBottom: 32 }}>
                  <Title level={3} style={{ marginBottom: 8 }}>
                    课堂优化报告
                  </Title>
                  <Text type="secondary">
                    {classrooms.find((item) => item.id === selectedClass)?.name || '未选择班级'}
                  </Text>
                </div>
                <Row gutter={16}>
                  <Col span={12}>
                    <Card size="small" title="导出维度">
                      <Tag color="blue">
                        {reportType === 'single' ? '单课堂报告' : reportType === 'weekly' ? '周度报告' : '月度报告'}
                      </Tag>
                    </Card>
                  </Col>
                  <Col span={12}>
                    <Card size="small" title="时间范围">
                      <Text>
                        {effectiveDateRange
                          ? `${effectiveDateRange[0].format('YYYY-MM-DD')} ~ ${effectiveDateRange[1].format('YYYY-MM-DD')}`
                          : '全部时间'}
                      </Text>
                    </Card>
                  </Col>
                </Row>
              </div>
            </Card>
          </div>
        );
      }
      return null;
    default:
      return null;
    }
  };

  return (
    <div>
      <Card>
        <Steps current={currentStep} items={steps} />
        {renderStepContent()}
      </Card>
    </div>
  );
};

export default ReportExport;
