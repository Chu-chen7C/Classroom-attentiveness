-- ========================================
-- 009 学生账号生命周期
-- 首次登录强制修改密码标记
-- ========================================
USE ClassroomAttention;
GO

IF COL_LENGTH('dbo.Users', 'must_change_password') IS NULL
    ALTER TABLE dbo.Users ADD must_change_password BIT NOT NULL
        CONSTRAINT DF_Users_must_change_password DEFAULT 0;
GO

PRINT 'Account lifecycle schema applied.';
GO
