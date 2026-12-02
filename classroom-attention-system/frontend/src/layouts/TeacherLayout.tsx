import { Layout, Menu, Avatar, Dropdown, Space, Typography, Modal, Input, Button, message, Tooltip, Tag } from 'antd';
import {
  DashboardOutlined,
  TeamOutlined,
  UserOutlined,
  LogoutOutlined,
  BellOutlined,
  RobotOutlined,
  SettingOutlined,
  CalendarOutlined,
  QuestionCircleOutlined,
  SafetyCertificateOutlined,
  CloudServerOutlined,
} from '@ant-design/icons';
import HistoryIcon from '../assets/历史数据.svg';
import MonitorIcon from '../assets/监控.svg';
import MonitorDataIcon from '../assets/数据.svg';
import MonitorServiceIcon from '../assets/监控服务.svg';
import FaceIcon from '../assets/录入人脸.svg';
import ReportIcon from '../assets/报告.svg';
import { Suspense, lazy, useEffect, useState } from 'react';
import { Outlet, useLocation, useNavigate } from 'react-router-dom';
import type { User } from '../types';
import Particles from '../components/Particles';
import PageSkeleton from '../components/PageSkeleton';
import { changePassword } from '../services/auth';
import { exitImpersonation } from '../services/admin';

const CameraMonitor = lazy(() => import('../pages/teacher/CameraMonitor'));

const { Header, Sider, Content } = Layout;
const { Text } = Typography;

interface TeacherLayoutProps {
  user: User
  onLogout: () => void
}

const TeacherLayout = ({ user, onLogout }: TeacherLayoutProps) => {
  const location = useLocation();
  const navigate = useNavigate();
  const normalizedPath = location.pathname.replace(/\/+$/, '') || '/';
  const isMonitorRoute = normalizedPath === '/monitor';
  // 首次进入监控页后再挂载，之后仅切换显示，避免重复挂载抢占/中断摄像头
  const [monitorMounted, setMonitorMounted] = useState(() => isMonitorRoute);
  const [profileOpen, setProfileOpen] = useState(false);
  const [pwdOld, setPwdOld] = useState('');
  const [pwdNew, setPwdNew] = useState('');
  const [pwdLoading, setPwdLoading] = useState(false);
  const [adminViewName] = useState(() => localStorage.getItem('adminViewTeacher') || '');
  useEffect(() => {
    if (isMonitorRoute) setMonitorMounted(true);
  }, [isMonitorRoute]);
  // 课表/课堂互动的子页面仍高亮各自一级菜单
  const menuKey = normalizedPath.startsWith('/schedule')
    ? '/schedule'
    : normalizedPath.startsWith('/interactions')
      ? '/interactions'
      : normalizedPath;

  const menuItems = [
    {
      type: 'group' as const,
      label: '教学',
      children: [
        {
          key: '/dashboard',
          icon: <DashboardOutlined style={{ fontSize: 28 }} />,
          label: '首页概览',
        },
        {
          key: '/assistant',
          icon: <RobotOutlined style={{ fontSize: 28 }} />,
          label: 'AI 助教',
        },
        {
          key: '/classes',
          icon: <TeamOutlined style={{ fontSize: 28 }} />,
          label: '班级管理',
        },
        {
          key: '/schedule',
          icon: <CalendarOutlined style={{ fontSize: 28 }} />,
          label: '我的课表',
        },
        {
          key: '/interactions',
          icon: <QuestionCircleOutlined style={{ fontSize: 28 }} />,
          label: '课堂互动',
        },
        {
          key: '/face-register',
          icon: <img src={FaceIcon} style={{ width: 28, height: 28, filter: 'brightness(0) invert(1)' }} />,
          label: '人脸录入',
        },
      ],
    },
    {
      type: 'group' as const,
      label: '课堂数据',
      children: [
        {
          key: '/monitor',
          icon: <img src={MonitorIcon} style={{ width: 28, height: 28, filter: 'brightness(0) invert(1)' }} />,
          label: '摄像头监控',
        },
        {
          key: '/realtime',
          icon: <img src={MonitorDataIcon} style={{ width: 28, height: 28, filter: 'brightness(0) invert(1)' }} />,
          label: '实时监控数据',
        },
        {
          key: '/history',
          icon: <img src={HistoryIcon} style={{ width: 28, height: 28, filter: 'brightness(0) invert(1)' }} />,
          label: '历史复盘',
        },
        {
          key: '/report',
          icon: <img src={ReportIcon} style={{ width: 28, height: 28, filter: 'brightness(0) invert(1)' }} />,
          label: '报告导出',
        },
      ],
    },
    {
      key: 'system-group',
      icon: <SettingOutlined style={{ fontSize: 26 }} />,
      label: '系统',
      children: [
        {
          key: '/audit',
          icon: <SafetyCertificateOutlined style={{ fontSize: 22 }} />,
          label: '安全审计',
        },
        {
          key: '/system',
          icon: <CloudServerOutlined style={{ fontSize: 22 }} />,
          label: '系统状态',
        },
      ],
    },
  ];

  const userMenuItems = [
    {
      key: 'profile',
      icon: <UserOutlined />,
      label: '个人中心',
    },
    {
      type: 'divider' as const,
    },
    {
      key: 'logout',
      icon: <LogoutOutlined />,
      label: '退出登录',
      danger: true,
    },
  ];

  const handleMenuClick = ({ key }: { key: string }) => {
    if (key === 'logout') {
      onLogout();
    } else if (key === 'profile') {
      setProfileOpen(true);
    } else {
      navigate(key);
    }
  };

  const handleChangePassword = async () => {
    if (pwdNew.length < 8) {
      message.warning('新密码至少 8 位');
      return;
    }
    setPwdLoading(true);
    try {
      await changePassword(user.username, pwdOld, pwdNew);
      message.success('密码已修改，请重新登录');
      setProfileOpen(false);
      setPwdOld('');
      setPwdNew('');
      onLogout();
    } catch (err: any) {
      message.error(err?.error || '修改密码失败');
    } finally {
      setPwdLoading(false);
    }
  };

  const handleExitAdminView = async () => {
    try {
      await exitImpersonation();
    } catch (err: any) {
      message.error(err?.error || '返回管理员失败，请重新登录管理员账号');
      return;
    }
    localStorage.removeItem('adminViewTeacher');
    window.location.assign('/admin');
  };

  return (
    <Layout style={{ minHeight: '100vh', background: '#f8fafc' }}>
      <style>
        {`
          .blob-sider .ant-layout-sider-children {
            position: relative;
            background-image: radial-gradient(circle at 50% 50%, #0000 0, #0000 2px, hsl(0 0% 4%) 2px);
            background-size: 8px 8px;
            width: 100%;
            height: 100%;
            overflow: hidden;
          }
          .blob-sider .ant-layout-sider-children::before {
            content: "";
            position: absolute;
            inset: -8em;
            z-index: 0;
            --f: blur(7em) brightness(5);
            animation: blobs-bg 150s linear infinite, hue-thingy 5s linear infinite;
            filter: var(--f);
            background-color: #000;
            background-image:
              radial-gradient(ellipse 66px 50px at 50% 50%, #0f0 0%, transparent 100%),
              radial-gradient(ellipse 77px 60px at 50% 50%, #0f0 0%, transparent 100%),
              radial-gradient(ellipse 78px 100px at 50% 50%, #0f0 0%, transparent 100%),
              radial-gradient(ellipse 73px 96px at 50% 50%, #0f0 0%, transparent 100%),
              radial-gradient(ellipse 76px 77px at 50% 50%, #0f0 0%, transparent 100%),
              radial-gradient(ellipse 66px 51px at 50% 50%, #0f0 0%, transparent 100%),
              radial-gradient(ellipse 90px 57px at 50% 50%, #0f0 0%, transparent 100%),
              radial-gradient(ellipse 89px 93px at 50% 50%, #0f0 0%, transparent 100%);
            background-size: 726px 576px, 1242px 454px, 876px 1160px, 691px 873px, 914px 550px, 1159px 340px, 1017px 831px, 313px 977px;
            pointer-events: none;
          }
          .blob-sider .ant-layout-sider-children::after {
            content: "";
            position: absolute;
            inset: 0;
            z-index: 1;
            backdrop-filter: hue-rotate(90deg);
            mask: linear-gradient(45deg, #0000, #000);
            animation: rotaty 5s linear infinite;
            transform-origin: center;
            pointer-events: none;
          }
          .blob-sider .ant-layout-sider-children > * {
            position: relative;
            z-index: 2;
          }
          .main-grid-bg {
            position: relative;
            background:
              linear-gradient(125deg, rgba(56, 189, 248, 0.22) 0%, transparent 52%),
              linear-gradient(235deg, rgba(125, 211, 252, 0.28) 0%, transparent 48%),
              linear-gradient(180deg, rgba(224, 242, 254, 0.95) 0%, rgba(240, 249, 255, 0.92) 45%, rgba(219, 234, 254, 0.88) 100%) !important;
            box-shadow: 0 4px 8px rgba(0, 0, 0, 0.1);
            overflow: hidden;
          }
          .main-grid-bg::before {
            content: "";
            position: absolute;
            width: 100%;
            height: 100%;
            background-image:
              linear-gradient(90deg, rgba(255, 255, 255, 0.18) 1px, transparent 1px),
              linear-gradient(rgba(255, 255, 255, 0.14) 1px, transparent 1px);
            background-size: 20px 20px;
            pointer-events: none;
            z-index: 0;
          }
          .main-grid-bg > * {
            position: relative;
            z-index: 1;
          }
          .content-grid-bg {
            position: relative;
            background:
              linear-gradient(125deg, rgba(56, 189, 248, 0.2) 0%, transparent 52%),
              linear-gradient(235deg, rgba(125, 211, 252, 0.26) 0%, transparent 48%),
              linear-gradient(180deg, rgba(255, 255, 255, 0.38) 0%, rgba(224, 242, 254, 0.96) 36%, rgba(219, 234, 254, 0.92) 100%) !important;
            box-shadow: 0 4px 8px rgba(0, 0, 0, 0.1) !important;
            border-radius: 10px !important;
            overflow: hidden;
          }
          .content-grid-bg::before {
            content: "";
            position: absolute;
            width: 100%;
            height: 100%;
            background-image:
              linear-gradient(90deg, rgba(255, 255, 255, 0.18) 1px, transparent 1px),
              linear-gradient(rgba(255, 255, 255, 0.14) 1px, transparent 1px);
            background-size: 20px 20px;
            pointer-events: none;
            z-index: 0;
          }
          .content-grid-bg > * {
            position: relative;
            z-index: 1;
          }
          @keyframes hue-thingy {
            0% { filter: var(--f) hue-rotate(0deg); }
            to { filter: var(--f) hue-rotate(1turn); }
          }
          @keyframes rotaty {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
          }
          @keyframes blobs-bg {
            0% {
              background-position: 271px 478px, 62px 291px, 67px 861px, 553px 413px, 36px 392px, 1077px 226px, 400px 799px, 7px 264px;
            }
            to {
              background-position: -14975px -2978px, 31112px 11187px, -20081px 8981px, 11609px -3952px, -12760px 12492px, -9354px 2946px, 9553px 21574px, 946px 9057px;
            }
          }
          .blob-sider .ant-menu-item-group-title {
            color: rgba(255, 255, 255, 0.45) !important;
            font-size: 12px;
            letter-spacing: 1px;
            padding: 14px 20px 4px !important;
          }
        `}
      </style>
      {/* 侧边栏 */}
      <Sider
        className="blob-sider"
        theme="light"
        width={260}
        style={{
          background: '#05070a',
          boxShadow: '4px 0 20px rgba(0,0,0,0.15)',
          zIndex: 10,
        }}
      >
        {/* Logo区域 */}
        <div
          style={{
            height: 80,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            borderBottom: '1px solid rgba(255,255,255,0.1)',
            padding: '0 20px',
          }}
        >
          <div
            style={{
              width: 44,
              height: 44,
              borderRadius: 12,
              background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              marginRight: 12,
              boxShadow: '0 4px 15px rgba(102, 126, 234, 0.4)',
            }}
          >
            <img src={MonitorServiceIcon} style={{ width: 22, height: 22 }} />
          </div>
          <div>
            <div style={{ fontSize: 16, fontWeight: 600, color: '#fff' }}>
              课堂专注度
            </div>
            <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.6)' }}>
              智能分析系统
            </div>
          </div>
        </div>

        {/* 菜单 */}
        <Menu
          mode="inline"
          selectedKeys={[menuKey]}
          defaultOpenKeys={menuKey.startsWith('/audit') || menuKey.startsWith('/system') ? ['system-group'] : []}
          items={menuItems}
          onClick={handleMenuClick}
          style={{
            background: 'transparent',
            borderRight: 0,
            padding: '16px 12px',
          }}
          theme="dark"
        />

      </Sider>

      <Layout className="main-grid-bg">
        {/* 粒子背景 */}
        <div style={{ position: 'relative', width: '100%', height: 72 }}>
          <Particles
            particleColors={['#ffffff']}
            particleCount={200}
            particleSpread={10}
            speed={0.1}
            particleBaseSize={100}
            moveParticlesOnHover
            alphaParticles={false}
            disableRotation={false}
            pixelRatio={1}
          />
        </div>
        {/* 顶部导航 */}
        <Header
          style={{
            background: 'transparent',
            padding: '0 32px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            boxShadow: '0 2px 10px rgba(0,0,0,0.04)',
            height: 72,
            position: 'absolute',
            top: 0,
            left: 0,
            right: 0,
            zIndex: 10,
          }}
        >
          {/* 页面标题 */}
          <div>
            <Text
              style={{
                fontSize: 20,
                fontWeight: 600,
                color: '#1a1a2e',
              }}
            >
              {menuItems.find((item) => item.key === menuKey)?.label ||
                '课堂专注度智能分析系统'}
            </Text>
          </div>

          {/* 右侧操作区 */}
          <Space size={20}>
            {adminViewName && (
              <Space size={8}>
                <Tag color="gold">教师视图：{adminViewName}</Tag>
                <Button size="small" onClick={() => void handleExitAdminView()}>
                  返回管理员
                </Button>
              </Space>
            )}
            {/* 通知 */}
            <Tooltip title="查看实时警报">
              <div
                onClick={() => navigate('/realtime')}
                style={{
                  width: 40,
                  height: 40,
                  borderRadius: 10,
                  background: '#f8fafc',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  cursor: 'pointer',
                  transition: 'all 0.3s',
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.background = '#e6f7ff';
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.background = '#f8fafc';
                }}
              >
                <BellOutlined style={{ fontSize: 18, color: '#666' }} />
              </div>
            </Tooltip>

            {/* 用户下拉 */}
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
                  padding: '6px 16px 6px 6px',
                  borderRadius: 12,
                  background: '#f8fafc',
                  cursor: 'pointer',
                  transition: 'all 0.3s',
                }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.background = '#e6f7ff';
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.background = '#f8fafc';
                }}
              >
                <Avatar
                  size={36}
                  style={{
                    background: 'linear-gradient(135deg, #667eea 0%, #764ba2 100%)',
                  }}
                >
                  {(user.name || user.username || 'U').charAt(0)}
                </Avatar>
                <div>
                  <div style={{ fontSize: 14, fontWeight: 600, color: '#1a1a2e' }}>
                    {user.name || user.username || '未知用户'}
                  </div>
                  <div style={{ fontSize: 12, color: '#999' }}>
                    {user.role === 'teacher' ? '教师' : '学生'}
                  </div>
                </div>
              </div>
            </Dropdown>
          </Space>
        </Header>

        {/* 内容区域 */}
        <Content
          className="content-grid-bg"
          style={{
            margin: 24,
            padding: 28,
            minHeight: 280,
            boxShadow: 'none',
          }}
        >
          {/* 首次进入监控页后挂载，之后仅切换显示，避免重新挂载抢占/中断摄像头 */}
          {monitorMounted && (
            <div style={{ display: isMonitorRoute ? 'block' : 'none' }}>
              <Suspense fallback={<PageSkeleton rows={4} cards={1} />}>
                <CameraMonitor />
              </Suspense>
            </div>
          )}
          <div style={{ display: isMonitorRoute ? 'none' : 'block' }}>
            <Outlet />
          </div>
        </Content>
      </Layout>

      <Modal
        title="个人中心"
        open={profileOpen}
        onCancel={() => setProfileOpen(false)}
        footer={null}
        width={440}
      >
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Text>姓名：{user.name}</Text>
          <Text>账号：{user.username}</Text>
          <Text>角色：教师</Text>
          <div style={{ borderTop: '1px solid #f0f0f0', margin: '4px 0' }} />
          <Text strong>修改密码</Text>
          <Input.Password
            placeholder="当前密码"
            value={pwdOld}
            onChange={(e) => setPwdOld(e.target.value)}
          />
          <Input.Password
            placeholder="新密码（至少 8 位）"
            value={pwdNew}
            onChange={(e) => setPwdNew(e.target.value)}
          />
          <Button type="primary" loading={pwdLoading} onClick={() => void handleChangePassword()}>
            保存新密码
          </Button>
          <Text type="secondary" style={{ fontSize: 12 }}>
            修改成功后需要重新登录。
          </Text>
        </Space>
      </Modal>
    </Layout>
  );
};

export default TeacherLayout;
