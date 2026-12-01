import './polyfills';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { useEffect, useState } from 'react';
import { Spin } from 'antd';
import type { User } from './types';
import TeacherLayout from './layouts/TeacherLayout';
import StudentLayout from './layouts/StudentLayout';
import Login from './pages/Login';
import Register from './pages/Register';
import { getCurrentUser, logout as logoutApi } from './services/auth';
import { loadAttentionScoringConfig } from './services/attention';
import TeacherDashboard from './pages/teacher/Dashboard';
import ClassManager from './pages/teacher/ClassManager';
import FaceRegister from './pages/teacher/FaceRegister';
import RealtimeMonitor from './pages/teacher/RealtimeMonitor';
import HistoryReview from './pages/teacher/HistoryReview';
import ReportExport from './pages/teacher/ReportExport';
import AuditLogs from './pages/teacher/AuditLogs';
import SystemStatus from './pages/teacher/SystemStatus';
import AgentAssistant from './pages/teacher/AgentAssistant';
import ScheduleTimetable from './pages/teacher/ScheduleTimetable';
import CourseData from './pages/teacher/CourseData';
import StudentDetail from './pages/teacher/StudentDetail';
import InteractionList from './pages/teacher/InteractionList';
import InteractionRun from './pages/teacher/InteractionRun';
import StudentPortal from './pages/student/StudentPortal';

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [showRegister, setShowRegister] = useState(false);
  const [bootstrapping, setBootstrapping] = useState(true);

  const handleLogin = (userData: User) => {
    setUser(userData);
  };

  const handleLogout = async () => {
    try {
      await logoutApi();
    } catch {
      // ignore
    }
    setUser(null);
  };

  const handleRegister = (userData: User) => {
    setUser(userData);
    setShowRegister(false);
  };

  useEffect(() => {
    let cancelled = false;

    const bootstrap = async () => {
      // 评分配置加载失败会自动降级为默认值，不阻塞页面启动
      void loadAttentionScoringConfig();
      const MAX_SESSION_RETRIES = 4;
      const RETRY_DELAY_MS = 3000;
      try {
        for (let attempt = 1; attempt <= MAX_SESSION_RETRIES; attempt++) {
          try {
            const me = await getCurrentUser();
            if (cancelled) return;
            setUser({
              id: me.id,
              username: me.username,
              name: me.realName,
              role: me.role as User['role'],
            });
            return;
          } catch (err: any) {
            if (cancelled) return;
            // 401=明确未登录，直接进登录页；其余失败（后端重启/网络抖动）自动重试，避免有会话却被踢回登录页
            if (err?.code === 401) break;
            if (attempt < MAX_SESSION_RETRIES) {
              console.warn(`[App] 会话恢复失败（第 ${attempt}/${MAX_SESSION_RETRIES} 次），`
                + `后端可能正在启动，${RETRY_DELAY_MS / 1000} 秒后自动重试`);
              await new Promise((r) => window.setTimeout(r, RETRY_DELAY_MS));
              if (cancelled) return;
            }
          }
        }
        if (!cancelled) setUser(null);
      } finally {
        if (!cancelled) setBootstrapping(false);
      }
    };

    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, []);

  if (bootstrapping) {
    return (
      <div
        style={{
          minHeight: '100vh',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          background: 'linear-gradient(180deg, #f0f9ff 0%, #e0f2fe 100%)',
        }}
      >
        <Spin size="large" tip="正在加载...">
          <div style={{ padding: 8 }} />
        </Spin>
      </div>
    );
  }

  // 未登录时显示登录或注册页面
  if (!user) {
    if (showRegister) {
      return <Register onRegister={handleRegister} onBackToLogin={() => setShowRegister(false)} />;
    }
    return <Login onLogin={handleLogin} onRegister={() => setShowRegister(true)} />;
  }

  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Routes>
        {/* 教师端路由 */}
        {user.role === 'teacher' && (
          <Route path="/" element={<TeacherLayout user={user} onLogout={handleLogout} />}>
            <Route index element={<Navigate to="/dashboard" replace />} />
            <Route path="dashboard" element={<TeacherDashboard />} />
            <Route path="classes" element={<ClassManager />} />
            <Route path="schedule" element={<ScheduleTimetable />} />
            <Route path="schedule/:scheduleId/data" element={<CourseData />} />
            <Route path="schedule/:scheduleId/students/:studentId" element={<StudentDetail />} />
            <Route path="interactions" element={<InteractionList />} />
            <Route path="interactions/:interactionId" element={<InteractionRun />} />
            <Route path="face-register" element={<FaceRegister />} />
            {/* 监控页由 TeacherLayout 内常驻 CameraMonitor 渲染，避免重复挂载抢占摄像头 */}
            <Route path="monitor" element={null} />
            <Route path="realtime" element={<RealtimeMonitor />} />
            <Route path="history" element={<HistoryReview />} />
            <Route path="report" element={<ReportExport />} />
            <Route path="audit" element={<AuditLogs />} />
            <Route path="system" element={<SystemStatus />} />
            <Route path="assistant" element={<AgentAssistant />} />
          </Route>
        )}

        {/* 学生端路由 */}
        {user.role === 'student' && (
          <Route path="/" element={<StudentLayout user={user} onLogout={handleLogout} />}>
            <Route index element={<StudentPortal />} />
          </Route>
        )}

        {/* 默认重定向 */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
