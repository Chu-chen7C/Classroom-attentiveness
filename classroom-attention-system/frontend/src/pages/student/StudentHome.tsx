import { Card, Typography } from 'antd';
import { InfoCircleOutlined } from '@ant-design/icons';

const { Title, Paragraph } = Typography;

const StudentHome = () => (
  <Card>
    <Title level={4} style={{ marginTop: 0 }}>
      <InfoCircleOutlined style={{ marginRight: 8 }} />
      学生端
    </Title>
    <Paragraph type="secondary" style={{ marginBottom: 0 }}>
      课堂在线答题功能已移除。专注度分析、监控与报表请在教师端使用；您可在此查看账号信息或退出登录。
    </Paragraph>
  </Card>
);

export default StudentHome;
