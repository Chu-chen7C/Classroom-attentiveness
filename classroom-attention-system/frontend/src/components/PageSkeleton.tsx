import { Card, Skeleton, Space } from 'antd';

interface PageSkeletonProps {
  rows?: number
  cards?: number
}

/** 页面级加载骨架：避免整页 Spin 造成的布局跳动。 */
const PageSkeleton = ({ rows = 6, cards = 2 }: PageSkeletonProps) => (
  <Space direction="vertical" size={16} style={{ width: '100%' }}>
    {Array.from({ length: cards }).map((_, index) => (
      <Card key={index}>
        <Skeleton active avatar={index === 0} paragraph={{ rows: index === 0 ? 2 : rows }} />
      </Card>
    ))}
  </Space>
);

export default PageSkeleton;
