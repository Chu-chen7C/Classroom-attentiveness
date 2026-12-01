-- ========================================
-- 011 学生周报分享
-- 生成带过期时间的分享令牌，公开页只展示脱敏后的周报
-- ========================================
USE ClassroomAttention;
GO

IF OBJECT_ID('dbo.ReportShares', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.ReportShares (
        id INT IDENTITY(1,1) PRIMARY KEY,
        token NVARCHAR(64) NOT NULL UNIQUE,
        student_id INT NOT NULL,
        classroom_id INT NOT NULL,
        expires_at DATETIME2 NOT NULL,
        revoked_at DATETIME2 NULL,
        view_count INT NOT NULL DEFAULT 0,
        created_at DATETIME2 DEFAULT GETDATE()
    );
    CREATE INDEX idx_report_shares_token ON ReportShares(token);
    CREATE INDEX idx_report_shares_student ON ReportShares(student_id, created_at DESC);
END
GO

PRINT 'Report shares table ready.';
GO
