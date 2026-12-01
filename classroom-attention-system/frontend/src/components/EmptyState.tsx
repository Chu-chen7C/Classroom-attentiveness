import { Button, Empty, Space, Typography } from 'antd';

interface EmptyStateProps {
  title: string
  description?: string
  actionText?: string
  onAction?: () => void
}

/** 统一空状态：一句话说明 + 一个下一步动作。 */
const EmptyState = ({ title, description, actionText, onAction }: EmptyStateProps) => (
  <Empty
    image={Empty.PRESENTED_IMAGE_SIMPLE}
    description={
      <Space direction="vertical" size={4}>
        <Typography.Text strong>{title}</Typography.Text>
        {description && (
          <Typography.Text type="secondary" style={{ fontSize: 13 }}>
            {description}
          </Typography.Text>
        )}
      </Space>
    }
  >
    {actionText && onAction && (
      <Button type="primary" onClick={onAction}>
        {actionText}
      </Button>
    )}
  </Empty>
);

export default EmptyState;
