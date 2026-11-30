-- ========================================
-- 003 课程表 (ClassSchedules)
-- 周重复模型：星期 + 节次区间 + 生效起止日期
-- ========================================
USE ClassroomAttention;
GO

IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[ClassSchedules]') AND type IN (N'U'))
BEGIN
    CREATE TABLE dbo.ClassSchedules (
        id INT IDENTITY(1,1) PRIMARY KEY,
        teacher_id INT NOT NULL,
        classroom_id INT NOT NULL,
        course_name NVARCHAR(100) NOT NULL,
        lecturer NVARCHAR(50),
        location NVARCHAR(100),
        weekday TINYINT NOT NULL,          -- 1=周一 ... 7=周日
        section_start TINYINT NOT NULL,    -- 1..12
        section_end TINYINT NOT NULL,      -- >= section_start
        start_date DATE NOT NULL,          -- 生效起始（通常为学期首周周一）
        end_date DATE,                     -- 生效结束，NULL 表示长期
        color NVARCHAR(20),
        created_at DATETIME2 NOT NULL DEFAULT GETDATE(),
        updated_at DATETIME2 NOT NULL DEFAULT GETDATE(),
        CONSTRAINT FK_ClassSchedules_Teacher FOREIGN KEY (teacher_id) REFERENCES dbo.Users(id),
        CONSTRAINT FK_ClassSchedules_Classroom FOREIGN KEY (classroom_id) REFERENCES dbo.Classrooms(id),
        CONSTRAINT CK_ClassSchedules_Weekday CHECK (weekday BETWEEN 1 AND 7),
        CONSTRAINT CK_ClassSchedules_Sections CHECK (
            section_start BETWEEN 1 AND 12
            AND section_end BETWEEN section_start AND 12
        )
    );
    CREATE INDEX idx_schedules_teacher ON dbo.ClassSchedules(teacher_id, weekday, section_start);
    CREATE INDEX idx_schedules_classroom ON dbo.ClassSchedules(classroom_id);
END
GO

PRINT 'ClassSchedules migration applied (if missing).';
GO
