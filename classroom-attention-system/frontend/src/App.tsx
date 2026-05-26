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
import StudentHome from './pages/student/StudentHome';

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
      try {
        await Promise.race([
          (async () => {
            await loadAttentionScoringConfig();
            const me = await getCurrentUser();
            if (cancelled) return;
            setUser({
              id: me.id,
              username: me.username,
              name: me.realName,
              role: me.role as User['role'],
            });
          })(),
          new Promise<never>((_, reject) => {
            window.setTimeout(() => reject(new Error('bootstrap timeout')), 15000);
          }),
        ]);
      } catch {
        if (cancelled) return;
        setUser(null);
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
        <Spin size="large" tip="正在加载..." />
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
            <Route path="face-register" element={<FaceRegister />} />
            {/* 监控页由 TeacherLayout 内常驻 CameraMonitor 渲染，避免重复挂载抢占摄像头 */}
            <Route path="monitor" element={null} />
            <Route path="realtime" element={<RealtimeMonitor />} />
            <Route path="history" element={<HistoryReview />} />
            <Route path="report" element={<ReportExport />} />
          </Route>
        )}

        {/* 学生端路由 */}
        {user.role === 'student' && (
          <Route path="/" element={<StudentLayout user={user} onLogout={handleLogout} />}>
            <Route index element={<StudentHome />} />
          </Route>
        )}

        {/* 默认重定向 */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
