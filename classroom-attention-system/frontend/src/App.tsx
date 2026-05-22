import './polyfills';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { useEffect, useState } from 'react';
import type { User } from './types';
import TeacherLayout from './layouts/TeacherLayout';
import StudentLayout from './layouts/StudentLayout';
import Login from './pages/Login';
import Register from './pages/Register';
import { getCurrentUser, logout as logoutApi } from './services/auth';
import TeacherDashboard from './pages/teacher/Dashboard';
import ClassManager from './pages/teacher/ClassManager';
import FaceRegister from './pages/teacher/FaceRegister';
import CameraMonitor from './pages/teacher/CameraMonitor';
import RealtimeMonitor from './pages/teacher/RealtimeMonitor';
import AdvancedMonitor from './pages/teacher/AdvancedMonitor';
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
        const me = await getCurrentUser();
        if (cancelled) return;
        setUser({
          id: me.id,
          username: me.username,
          name: me.realName,
          role: me.role as any,
        });
      } catch {
        if (cancelled) return;
        setUser(null);
      } finally {
        if (!cancelled) setBootstrapping(false);
      }
    };
    bootstrap();
    return () => { cancelled = true; };
  }, []);

  if (bootstrapping) {
    return null;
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
            <Route path="monitor" element={<CameraMonitor />} />
            <Route path="realtime" element={<RealtimeMonitor />} />
            <Route path="advanced" element={<AdvancedMonitor />} />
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
