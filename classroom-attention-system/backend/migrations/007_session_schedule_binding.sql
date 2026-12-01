-- ========================================
-- 007 课堂会话绑定课表
-- 让监控会话可关联到「我的课表」中的某门课与上课日期，
-- 课程分析、AI 课程对比、质量面板不再依赖时间猜测。
-- ========================================
USE ClassroomAttention;
GO

IF COL_LENGTH('dbo.ClassSessions', 'schedule_id') IS NULL
    ALTER TABLE dbo.ClassSessions ADD schedule_id INT NULL;
GO

IF COL_LENGTH('dbo.ClassSessions', 'course_date') IS NULL
    ALTER TABLE dbo.ClassSessions ADD course_date DATE NULL;
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_sessions_schedule' AND object_id = OBJECT_ID('dbo.ClassSessions'))
    CREATE INDEX idx_sessions_schedule ON dbo.ClassSessions(schedule_id, start_time);
GO

PRINT 'Session-schedule binding applied.';
GO
