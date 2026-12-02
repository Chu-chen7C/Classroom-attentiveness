import './polyfills';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { Suspense, lazy, useEffect, useState } from 'react';
import { Spin } from 'antd';
import type { User } from './types';
import TeacherLayout from './layouts/TeacherLayout';
import StudentLayout from './layouts/StudentLayout';
import Login from './pages/Login';
import { getCurrentUser, logout as logoutApi } from './services/auth';
import { loadAttentionScoringConfig } from './services/attention';

const TeacherDashboard = lazy(() => import('./pages/teacher/Dashboard'));
const ClassManager = lazy(() => import('./pages/teacher/ClassManager'));
const FaceRegister = lazy(() => import('./pages/teacher/FaceRegister'));
const RealtimeMonitor = lazy(() => import('./pages/teacher/RealtimeMonitor'));
const HistoryReview = lazy(() => import('./pages/teacher/HistoryReview'));
const ReportExport = lazy(() => import('./pages/teacher/ReportExport'));
const AuditLogs = lazy(() => import('./pages/teacher/AuditLogs'));
const SystemStatus = lazy(() => import('./pages/teacher/SystemStatus'));
const AgentAssistant = lazy(() => import('./pages/teacher/AgentAssistant'));
const ScheduleTimetable = lazy(() => import('./pages/teacher/ScheduleTimetable'));
const CourseData = lazy(() => import('./pages/teacher/CourseData'));
const StudentDetail = lazy(() => import('./pages/teacher/StudentDetail'));
const InteractionList = lazy(() => import('./pages/teacher/InteractionList'));
const InteractionRun = lazy(() => import('./pages/teacher/InteractionRun'));
const StudentPortal = lazy(() => import('./pages/student/StudentPortal'));
const AdminLayout = lazy(() => import('./layouts/AdminLayout'));
const AdminTeachers = lazy(() => import('./pages/admin/AdminTeachers'));
const AdminClasses = lazy(() => import('./pages/admin/AdminClasses'));

const RouteFallback = () => (
  <div style={{ padding: 48, textAlign: 'center' }}>
    <Spin size="large" />
  </div>
);

function App() {
  const [user, setUser] = useState<User | null>(null);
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

  // 未登录时显示登录页面（公开注册已关闭，学生账号由教师开通）
  if (!user) {
    return <Login onLogin={handleLogin} />;
  }

  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Suspense fallback={<RouteFallback />}>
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

        {/* 系统管理员路由 */}
        {user.role === 'admin' && (
          <Route path="/" element={<Navigate to="/admin" replace />} />
        )}
        {user.role === 'admin' && (
          <Route path="/admin" element={<AdminLayout user={user} onLogout={handleLogout} />}>
            <Route index element={<Navigate to="teachers" replace />} />
            <Route path="teachers" element={<AdminTeachers />} />
            <Route path="classes" element={<AdminClasses />} />
          </Route>
        )}

        {/* 默认重定向 */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </Suspense>
    </BrowserRouter>
  );
}

export default App;
