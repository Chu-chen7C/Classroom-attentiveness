import React, { Suspense, lazy } from 'react';
import ReactDOM from 'react-dom/client';
import { ConfigProvider } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import App from './App';
import './index.css';

const PublicWeeklyReport = lazy(() => import('./pages/public/WeeklyReportPage'));
const shareMatch = window.location.pathname.match(/^\/share\/report\/([^/]+)/);

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ConfigProvider locale={zhCN}>
      {shareMatch ? (
        <Suspense fallback={<div style={{ padding: 80, textAlign: 'center' }}>正在加载周报…</div>}>
          <PublicWeeklyReport token={decodeURIComponent(shareMatch[1])} />
        </Suspense>
      ) : (
        <App />
      )}
    </ConfigProvider>
  </React.StrictMode>,
);
