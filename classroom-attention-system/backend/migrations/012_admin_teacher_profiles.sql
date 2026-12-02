-- ========================================
-- 012 系统管理员与教师档案
-- 1) Users.role 支持 admin
-- 2) Users 增加教师档案字段：工号、职位、年龄
-- 3) 初始 admin 账号升级为管理员角色
-- ========================================
USE ClassroomAttention;
GO

-- 删除旧的 teacher/student 角色约束（保留新的 CK_Users_role）
DECLARE @drop_sql NVARCHAR(MAX) = N'';
SELECT @drop_sql = @drop_sql + N'ALTER TABLE dbo.Users DROP CONSTRAINT ' + QUOTENAME(name) + N';'
FROM sys.check_constraints
WHERE parent_object_id = OBJECT_ID('dbo.Users')
  AND definition LIKE '%role%'
  AND name <> 'CK_Users_role';
IF @drop_sql <> N''
    EXEC sp_executesql @drop_sql;
GO

IF NOT EXISTS (
    SELECT 1 FROM sys.check_constraints
    WHERE parent_object_id = OBJECT_ID('dbo.Users') AND name = 'CK_Users_role'
)
    ALTER TABLE dbo.Users ADD CONSTRAINT CK_Users_role
        CHECK (role IN ('admin', 'teacher', 'student'));
GO

IF COL_LENGTH('dbo.Users', 'employee_number') IS NULL
    ALTER TABLE dbo.Users ADD employee_number NVARCHAR(50) NULL;
GO
IF COL_LENGTH('dbo.Users', 'position') IS NULL
    ALTER TABLE dbo.Users ADD position NVARCHAR(50) NULL;
GO
IF COL_LENGTH('dbo.Users', 'age') IS NULL
    ALTER TABLE dbo.Users ADD age INT NULL;
GO

UPDATE Users SET role = 'admin' WHERE username = 'admin';
GO

PRINT 'Admin role and teacher profile fields applied.';
GO
