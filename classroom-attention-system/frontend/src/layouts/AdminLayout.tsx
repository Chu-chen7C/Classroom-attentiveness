import { useMemo } from 'react';
import { Avatar, Dropdown, Layout, Menu, Space, Typography } from 'antd';
import {
  ApartmentOutlined,
  CrownOutlined,
  LogoutOutlined,
  TeamOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import type { User } from '../types';

const { Header, Sider, Content } = Layout;

interface AdminLayoutProps {
  user: User
  onLogout?: () => void
}

const AdminLayout = ({ user, onLogout }: AdminLayoutProps) => {
  const location = useLocation();
  const navigate = useNavigate();

  const menuItems = useMemo(() => [
    {
      key: '/admin/teachers',
      icon: <TeamOutlined />,
      label: '教师管理',
    },
    {
      key: '/admin/classes',
      icon: <ApartmentOutlined />,
      label: '班级管理',
    },
  ], []);

  const selectedKey = location.pathname.startsWith('/admin/classes')
    ? '/admin/classes'
    : '/admin/teachers';

  return (
    <Layout style={{ minHeight: '100vh', background: '#f5f7fb' }}>
      <Sider width={220} theme="dark">
        <div style={{ padding: '20px 16px', color: '#fff', display: 'flex', alignItems: 'center', gap: 10 }}>
          <CrownOutlined style={{ fontSize: 22 }} />
          <div>
            <div style={{ fontWeight: 600 }}>系统管理</div>
            <div style={{ fontSize: 12, opacity: 0.7 }}>课堂专注度平台</div>
          </div>
        </div>
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[selectedKey]}
          items={menuItems}
          onClick={({ key }) => navigate(key)}
        />
      </Sider>
      <Layout>
        <Header
          style={{
            background: '#fff',
            padding: '0 24px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            boxShadow: '0 2px 8px rgba(0,0,0,0.05)',
          }}
        >
          <Typography.Text strong style={{ fontSize: 16 }}>
            {selectedKey === '/admin/classes' ? '班级管理' : '教师管理'}
          </Typography.Text>
          <Dropdown
            menu={{
              items: [{ key: 'logout', icon: <LogoutOutlined />, label: '退出登录' }],
              onClick: ({ key }) => {
                if (key === 'logout') onLogout?.();
              },
            }}
          >
            <Space style={{ cursor: 'pointer' }}>
              <Avatar icon={<UserOutlined />} style={{ background: '#4f7cff' }} />
              <span>{user.name}</span>
              <span style={{ color: '#94a3b8', fontSize: 12 }}>系统管理员</span>
            </Space>
          </Dropdown>
        </Header>
        <Content style={{ padding: 24 }}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  );
};

export default AdminLayout;
