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
  Statistic,
  List,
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
  PrinterOutlined,
  EyeOutlined,
  ArrowRightOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { getClassrooms, type Classroom } from '../../services/classroom';

const { RangePicker } = DatePicker;
const { Title, Text } = Typography;

const ReportExport = () => {
  const [currentStep, setCurrentStep] = useState(0);
  const [reportType, setReportType] = useState<'single' | 'weekly' | 'monthly'>('single');
  const [selectedClass, setSelectedClass] = useState<string>('');
  const [dateRange, setDateRange] = useState<[dayjs.Dayjs, dayjs.Dayjs] | null>(null);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isComplete, setIsComplete] = useState(false);
  const [classrooms, setClassrooms] = useState<Classroom[]>([]);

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
    [classrooms]
  );

  const steps = [
    {
      title: '选择报告类型',
      icon: <FileTextOutlined />,
    },
    {
      title: '选择课堂',
      icon: <CalendarOutlined />,
    },
    {
      title: '生成报告',
      icon: <BarChartOutlined />,
    },
  ];

  const handleGenerate = () => {
    setIsGenerating(true);
    setIsComplete(false);
    setIsGenerating(false);
    setIsComplete(true);
    setCurrentStep(2);
  };

  const getFullUrl = (path: string) => {
    if (import.meta.env.DEV) return `/api${path}`;
    return `${import.meta.env.VITE_API_URL || 'http://localhost:5000'}${path}`;
  };

  const handleDownload = async () => {
    if (!selectedClass) return;
    try {
      const params = new URLSearchParams();
      if (dateRange) {
        params.append('startDate', dateRange[0].format('YYYY-MM-DD'));
        params.append('endDate', dateRange[1].format('YYYY-MM-DD'));
      }

      const resp = await fetch(
        getFullUrl(`/classrooms/${selectedClass}/report/export?${params.toString()}`),
        { credentials: 'include' }
      );
      if (!resp.ok) {
        throw new Error('下载失败');
      }
      const blob = await resp.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `课堂优化报告_${selectedClass}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      message.success('报告导出成功');
    } catch {
      message.error('报告导出失败');
    }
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
                <Card
                  size="small"
                  style={{ width: 400, marginLeft: 8 }}
                  styles={{ body: { padding: 12 } }}
                >
                  <Space>
                    <FileTextOutlined style={{ fontSize: 24, color: '#1890ff' }} />
                    <div>
                      <div style={{ fontWeight: 600 }}>单课堂报告</div>
                      <div style={{ color: '#666', fontSize: 12 }}>生成单次课堂的详细分析报告</div>
                    </div>
                  </Space>
                </Card>
              </Radio>
              <Radio value="weekly">
                <Card
                  size="small"
                  style={{ width: 400, marginLeft: 8 }}
                  styles={{ body: { padding: 12 } }}
                >
                  <Space>
                    <CalendarOutlined style={{ fontSize: 24, color: '#52c41a' }} />
                    <div>
                      <div style={{ fontWeight: 600 }}>周度报告</div>
                      <div style={{ color: '#666', fontSize: 12 }}>汇总一周内的课堂数据</div>
                    </div>
                  </Space>
                </Card>
              </Radio>
              <Radio value="monthly">
                <Card
                  size="small"
                  style={{ width: 400, marginLeft: 8 }}
                  styles={{ body: { padding: 12 } }}
                >
                  <Space>
                    <BarChartOutlined style={{ fontSize: 24, color: '#722ed1' }} />
                    <div>
                      <div style={{ fontWeight: 600 }}>月度报告</div>
                      <div style={{ color: '#666', fontSize: 12 }}>汇总整月的教学数据分析</div>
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
            <Form.Item label="选择课程">
              <Select
                placeholder="请选择要生成报告的课程"
                style={{ width: 400 }}
                value={selectedClass}
                onChange={setSelectedClass}
                options={classroomOptions}
              />
            </Form.Item>
            {reportType !== 'single' && (
              <Form.Item label="选择时间范围">
                <RangePicker
                  style={{ width: 400 }}
                  onChange={(dates) => setDateRange(dates as [dayjs.Dayjs, dayjs.Dayjs])}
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
              subTitle="课堂优化报告已生成，您可以预览或下载PDF文件"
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

            {/* 报告导出信息 */}
            <Card
              title="导出配置"
              style={{ marginTop: 24 }}
              extra={
                <Button icon={<PrinterOutlined />}>
                    打印
                </Button>
              }
            >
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
                      <Tag color="blue">{reportType === 'single' ? '单课堂报告' : reportType === 'weekly' ? '周度报告' : '月度报告'}</Tag>
                    </Card>
                  </Col>
                  <Col span={12}>
                    <Card size="small" title="时间范围">
                      <Text>{dateRange ? `${dateRange[0].format('YYYY-MM-DD')} ~ ${dateRange[1].format('YYYY-MM-DD')}` : '全部时间'}</Text>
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
