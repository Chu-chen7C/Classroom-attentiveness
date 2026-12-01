-- ========================================
-- 008 安全与合规
-- 1) 学生摄像头数据使用同意状态
-- 2) 统一审计日志表（账号操作、报告导出、同意记录等）
-- ========================================
USE ClassroomAttention;
GO

IF COL_LENGTH('dbo.Students', 'consent_at') IS NULL
    ALTER TABLE dbo.Students ADD consent_at DATETIME2 NULL;
GO
IF COL_LENGTH('dbo.Students', 'consent_version') IS NULL
    ALTER TABLE dbo.Students ADD consent_version NVARCHAR(20) NULL;
GO

IF OBJECT_ID('dbo.AuditLogs', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.AuditLogs (
        id BIGINT IDENTITY(1,1) PRIMARY KEY,
        teacher_id INT NULL,
        actor_role NVARCHAR(20) NULL,
        action NVARCHAR(100) NOT NULL,
        target_type NVARCHAR(50) NULL,
        target_id NVARCHAR(100) NULL,
        detail NVARCHAR(1000) NULL,
        ip NVARCHAR(64) NULL,
        created_at DATETIME2 DEFAULT GETDATE()
    );
END
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_audit_created' AND object_id = OBJECT_ID('dbo.AuditLogs'))
    CREATE INDEX idx_audit_created ON dbo.AuditLogs(created_at DESC);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_audit_teacher' AND object_id = OBJECT_ID('dbo.AuditLogs'))
    CREATE INDEX idx_audit_teacher ON dbo.AuditLogs(teacher_id, created_at DESC);
GO

PRINT 'Security & compliance schema applied.';
GO
