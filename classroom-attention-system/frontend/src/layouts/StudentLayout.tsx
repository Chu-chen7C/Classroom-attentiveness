import { Layout, Menu, Avatar, Dropdown, Space, Typography, Button } from 'antd'
import {
  UserOutlined,
  LogoutOutlined,
  CheckCircleOutlined,
} from '@ant-design/icons'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import type { User } from '../types'

const { Header, Content } = Layout
const { Text } = Typography

interface StudentLayoutProps {
  user: User
  onLogout?: () => void
}

const StudentLayout = ({ user }: StudentLayoutProps) => {
  const location = useLocation()
  const navigate = useNavigate()

  const menuItems = [
    {
      key: '/quiz',
      label: '课堂答题',
    },
    {
      key: '/result',
      label: '答题结果',
    },
  ]

  const userMenuItems = [
    {
      key: 'logout',
      icon: <LogoutOutlined />,
      label: '退出登录',
      danger: true,
    },
  ]

  const handleLogout = () => {
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    window.location.href = '/'
  }

  const handleMenuClick = ({ key }: { key: string }) => {
    if (key === 'logout') {
      handleLogout()
    } else {
      navigate(key)
    }
  }

  return (
    <Layout style={{ minHeight: '100vh', background: '#f0f2f5' }}>
      <Header
        style={{
          background: '#fff',
          padding: '0 32px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          boxShadow: '0 2px 8px rgba(0,0,0,0.06)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 40 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <div
              style={{
                width: 40,
                height: 40,
                borderRadius: 8,
                background: 'linear-gradient(135deg, #52c41a 0%, #389e0d 100%)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: '#fff',
                fontSize: 18,
                fontWeight: 600,
              }}
            >
              <CheckCircleOutlined />
            </div>
            <div>
              <div style={{ fontSize: 16, fontWeight: 600, color: '#1a1a2e' }}>
                课堂专注度
              </div>
              <div style={{ fontSize: 12, color: '#999' }}>
                学生端
              </div>
            </div>
          </div>

          <Menu
            mode="horizontal"
            selectedKeys={[location.pathname]}
            items={menuItems}
            onClick={handleMenuClick}
            style={{
              background: 'transparent',
              border: 0,
              minWidth: 200,
            }}
          />
        </div>

        <Dropdown
          menu={{ items: userMenuItems, onClick: handleMenuClick }}
          placement="bottomRight"
          arrow
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 12,
              padding: '4px 16px 4px 4px',
              borderRadius: 8,
              background: '#f8fafc',
              cursor: 'pointer',
              transition: 'all 0.3s',
            }}
          >
            <Avatar
              size={36}
              style={{
                background: 'linear-gradient(135deg, #52c41a 0%, #389e0d 100%)',
              }}
              icon={<UserOutlined />}
            />
            <div>
              <div style={{ fontSize: 14, fontWeight: 600, color: '#1a1a2e' }}>
                {user.name}
              </div>
              <div style={{ fontSize: 12, color: '#999' }}>
                学生
              </div>
            </div>
          </div>
        </Dropdown>
      </Header>
      <Content style={{ padding: 24 }}>
        <Outlet />
      </Content>
    </Layout>
  )
}

export default StudentLayout
