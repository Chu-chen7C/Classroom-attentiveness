-- ============================================================
-- 课堂专注度智能分析与互动优化系统 - 数据库 Schema
-- 数据库: ClassroomAttention
-- 认证: Windows 身份验证 (YANG)
-- ============================================================

-- 创建数据库（如果不存在）
IF NOT EXISTS (SELECT * FROM sys.databases WHERE name = 'ClassroomAttention')
BEGIN
    CREATE DATABASE ClassroomAttention;
END
GO

USE ClassroomAttention;
GO

-- ========================================
-- 1. 用户表 (Users)
-- ========================================
IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[Users]') AND type IN (N'U'))
BEGIN
    CREATE TABLE Users (
        id INT IDENTITY(1,1) PRIMARY KEY,
        username NVARCHAR(50) NOT NULL UNIQUE,
        password_hash NVARCHAR(255) NOT NULL,
        real_name NVARCHAR(50) NOT NULL,
        role NVARCHAR(20) NOT NULL CHECK (role IN ('admin', 'teacher', 'student')),
        email NVARCHAR(100),
        phone NVARCHAR(20),
        employee_number NVARCHAR(50),
        position NVARCHAR(50),
        age INT,
        teacher_id NVARCHAR(50),
        student_id NVARCHAR(50),
        avatar_url NVARCHAR(500),
        is_active BIT DEFAULT 1,
        must_change_password BIT NOT NULL DEFAULT 0,
        created_at DATETIME2 DEFAULT GETDATE(),
        updated_at DATETIME2 DEFAULT GETDATE(),
        last_login DATETIME2
    );

    CREATE INDEX idx_users_username ON Users(username);
    CREATE INDEX idx_users_role ON Users(role);
    CREATE INDEX idx_users_teacher_id ON Users(teacher_id);
    CREATE INDEX idx_users_student_id ON Users(student_id);
END
GO

-- ========================================
-- 2. 班级表 (Classrooms)
-- ========================================
IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[Classrooms]') AND type IN (N'U'))
BEGIN
    CREATE TABLE Classrooms (
        id INT IDENTITY(1,1) PRIMARY KEY,
        name NVARCHAR(100) NOT NULL,
        description NVARCHAR(500),
        teacher_id INT NOT NULL,
        student_count INT DEFAULT 0,
        course_type NVARCHAR(50),
        start_time DATETIME2,
        end_time DATETIME2,
        status NVARCHAR(20) DEFAULT 'ongoing' CHECK (status IN ('ongoing', 'ended', 'paused')),
        created_at DATETIME2 DEFAULT GETDATE(),
        updated_at DATETIME2 DEFAULT GETDATE(),
        FOREIGN KEY (teacher_id) REFERENCES Users(id)
    );

    CREATE INDEX idx_classrooms_teacher ON Classrooms(teacher_id);
    CREATE INDEX idx_classrooms_status ON Classrooms(status);
END
GO

-- ========================================
-- 3. 学生表 (Students)
-- ========================================
IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[Students]') AND type IN (N'U'))
BEGIN
    CREATE TABLE Students (
        id INT IDENTITY(1,1) PRIMARY KEY,
        user_id INT,
        classroom_id INT NOT NULL,
        student_number NVARCHAR(50) NOT NULL,
        real_name NVARCHAR(50) NOT NULL,
        seat_row INT,
        seat_col INT,
        face_registered BIT DEFAULT 0,
        -- 学生面部数据仅保存特征值，不保存原始图像
        face_features VARBINARY(MAX),
        -- 摄像头数据使用同意（合规）
        consent_at DATETIME2,
        consent_version NVARCHAR(20),
        join_time DATETIME2 DEFAULT GETDATE(),
        created_at DATETIME2 DEFAULT GETDATE(),
        updated_at DATETIME2 DEFAULT GETDATE(),
        FOREIGN KEY (user_id) REFERENCES Users(id),
        FOREIGN KEY (classroom_id) REFERENCES Classrooms(id)
    );

    CREATE INDEX idx_students_classroom ON Students(classroom_id);
    CREATE INDEX idx_students_student_num ON Students(student_number);
    CREATE INDEX idx_students_face_reg ON Students(face_registered);
END
GO

-- ========================================
-- 4. 专注度数据表 (AttentionData)
-- 核心业务表: 存储每条实时采集的专注度数据
-- ========================================
IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[AttentionData]') AND type IN (N'U'))
BEGIN
    CREATE TABLE AttentionData (
        id BIGINT IDENTITY(1,1) PRIMARY KEY,
        classroom_id INT NOT NULL,
        student_id INT NOT NULL,
        session_id NVARCHAR(100),

        -- 表情识别结果 (6类)
        expression_type NVARCHAR(30) NOT NULL CHECK (
            expression_type IN ('forward', 'head_down', 'eyes_closed', 'frown', 'mouth_open', 'smile')
        ),
        expression_score DECIMAL(3,2) DEFAULT 0,

        -- 姿态识别结果 (4类)
        posture_type NVARCHAR(30) NOT NULL CHECK (
            posture_type IN ('forward_sitting', 'turn_side', 'obvious_side', 'lie_on_desk')
        ),
        posture_score DECIMAL(3,2) DEFAULT 0,

        -- 加权计算结果
        attention_score DECIMAL(4,2) NOT NULL,
        attention_level NVARCHAR(10) NOT NULL CHECK (
            attention_level IN ('high', 'medium', 'low')
        ),

        -- 置信度
        confidence DECIMAL(4,3),

        timestamp DATETIME2 DEFAULT GETDATE(),

        FOREIGN KEY (classroom_id) REFERENCES Classrooms(id),
        FOREIGN KEY (student_id) REFERENCES Students(id)
    );

    -- 关键查询索引: 按时间+班级+学生
    CLUSTERED INDEX idx_attention_timestamp ON AttentionData(timestamp);
    CREATE INDEX idx_attention_classroom_student ON AttentionData(classroom_id, student_id);
    CREATE INDEX idx_attention_session ON AttentionData(session_id);
    CREATE INDEX idx_attention_level ON AttentionData(attention_level);
    CREATE INDEX idx_attention_timestamp_range ON AttentionData(timestamp, classroom_id);
    -- 复合索引优化常用查询
    CREATE INDEX idx_attention_composite_1 ON AttentionData(classroom_id, timestamp, attention_level);
    CREATE INDEX idx_attention_composite_2 ON AttentionData(student_id, timestamp, attention_score);
    CREATE INDEX idx_attention_composite_3 ON AttentionData(session_id, timestamp);
END
GO

-- ========================================
-- 5. 课堂会话表 (ClassSessions)
-- 每次上课的唯一会话记录
-- ========================================
IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[ClassSessions]') AND type IN (N'U'))
BEGIN
    CREATE TABLE ClassSessions (
        id INT IDENTITY(1,1) PRIMARY KEY,
        session_id NVARCHAR(100) NOT NULL UNIQUE,
        classroom_id INT NOT NULL,
        teacher_id INT NOT NULL,
        start_time DATETIME2 NOT NULL,
        end_time DATETIME2,
        status NVARCHAR(20) DEFAULT 'active' CHECK (status IN ('active', 'ended')),

        -- 会话统计摘要
        total_records INT DEFAULT 0,
        avg_attention_score DECIMAL(4,2),
        high_attention_rate DECIMAL(5,2),
        medium_attention_rate DECIMAL(5,2),
        low_attention_rate DECIMAL(5,2),

        -- 课表绑定（可选）：绑定后课程分析/AI 对比不再依赖时间猜测
        schedule_id INT,
        course_date DATE,

        created_at DATETIME2 DEFAULT GETDATE(),
        FOREIGN KEY (classroom_id) REFERENCES Classrooms(id),
        FOREIGN KEY (teacher_id) REFERENCES Users(id)
    );

    CREATE INDEX idx_sessions_classroom ON ClassSessions(classroom_id);
    CREATE INDEX idx_sessions_teacher ON ClassSessions(teacher_id);
    CREATE INDEX idx_sessions_status ON ClassSessions(status);
    CREATE INDEX idx_sessions_schedule ON ClassSessions(schedule_id, start_time);
END
GO

-- ========================================
-- 6. 专注状态时间记录表 (AttentionStateTimeline)
-- 新增: 记录每个学生在不同时间段的专注状态变化
-- 用于历史复盘功能，显示状态变化的时间段
-- ========================================
IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[AttentionStateTimeline]') AND type IN (N'U'))
BEGIN
    CREATE TABLE AttentionStateTimeline (
        id BIGINT IDENTITY(1,1) PRIMARY KEY,
        classroom_id INT NOT NULL,
        student_id INT NOT NULL,
        session_id NVARCHAR(100),

        -- 专注状态类型
        state_type NVARCHAR(30) NOT NULL CHECK (
            state_type IN (
                'looking_forward',    -- 正常注视前方
                'looking_left',       -- 向左看
                'looking_right',      -- 向右看
                'head_down',         -- 低头
                'eyes_closed',       -- 闭眼
                'frowning',          -- 皱眉
                'mouth_open',        -- 张嘴
                'low_light'         -- 光线不足
            )
        ),

        -- 专注度分数
        attention_score DECIMAL(4,2) NOT NULL,

        -- 时间段信息
        start_time DATETIME2 NOT NULL,
        end_time DATETIME2,
        duration_seconds INT DEFAULT 0,

        -- 状态详情
        state_details NVARCHAR(200),

        -- 时间戳
        created_at DATETIME2 DEFAULT GETDATE(),

        FOREIGN KEY (classroom_id) REFERENCES Classrooms(id),
        FOREIGN KEY (student_id) REFERENCES Students(id)
    );

    -- 关键索引: 按学生+时间查询
    CLUSTERED INDEX idx_timeline_student_time ON AttentionStateTimeline(student_id, start_time);
    CREATE INDEX idx_timeline_classroom ON AttentionStateTimeline(classroom_id);
    CREATE INDEX idx_timeline_session ON AttentionStateTimeline(session_id);
    CREATE INDEX idx_timeline_state_type ON AttentionStateTimeline(state_type);
    -- 复合索引优化时间段查询
    CREATE INDEX idx_timeline_composite_1 ON AttentionStateTimeline(classroom_id, start_time, end_time);
    CREATE INDEX idx_timeline_composite_2 ON AttentionStateTimeline(state_type, start_time);
END
GO

-- ========================================
-- 7. 互动建议表 (InteractionSuggestions)
-- ========================================
IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[InteractionSuggestions]') AND type IN (N'U'))
BEGIN
    CREATE TABLE InteractionSuggestions (
        id INT IDENTITY(1,1) PRIMARY KEY,
        session_id NVARCHAR(100),
        classroom_id INT NOT NULL,

        suggestion_type NVARCHAR(30) NOT NULL CHECK (
            suggestion_type IN ('group_discussion', 'targeted_question', 'thinking_question', 'break')
        ),
        title NVARCHAR(200) NOT NULL,
        description NVARCHAR(1000),
        duration_minutes INT DEFAULT 5,
        materials NVARCHAR(1000),
        trigger_condition NVARCHAR(500),
        priority NVARCHAR(10) NOT NULL CHECK (priority IN ('P0', 'P1', 'P2', 'P3')),

        status NVARCHAR(20) DEFAULT 'pending' CHECK (
            status IN ('pending', 'executed', 'dismissed', 'expired')
        ),

        -- 执行信息
        executed_by INT,
        executed_at DATETIME2,

        -- 效果评估
        before_attention_rate DECIMAL(5,2),
        after_attention_rate DECIMAL(5,2),
        effect NVARCHAR(20) CHECK (effect IN ('effective', 'ineffective', 'pending')) DEFAULT 'pending',

        created_at DATETIME2 DEFAULT GETDATE(),
        FOREIGN KEY (session_id) REFERENCES ClassSessions(session_id),
        FOREIGN KEY (classroom_id) REFERENCES Classrooms(id),
        FOREIGN KEY (executed_by) REFERENCES Users(id)
    );

    CREATE INDEX idx_suggestions_session ON InteractionSuggestions(session_id);
    CREATE INDEX idx_suggestions_classroom ON InteractionSuggestions(classroom_id);
    CREATE INDEX idx_suggestions_priority ON InteractionSuggestions(priority);
    CREATE INDEX idx_suggestions_status ON InteractionSuggestions(status);
    -- 复合索引优化建议查询
    CREATE INDEX idx_suggestions_composite_1 ON InteractionSuggestions(classroom_id, status, priority);
    CREATE INDEX idx_suggestions_composite_2 ON InteractionSuggestions(session_id, created_at);
END
GO

-- ========================================
-- 8. 系统设置表 (SystemSettings)
-- ========================================
IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[SystemSettings]') AND type IN (N'U'))
BEGIN
    CREATE TABLE SystemSettings (
        id INT IDENTITY(1,1) PRIMARY KEY,
        setting_key NVARCHAR(100) NOT NULL UNIQUE,
        setting_value NVARCHAR(1000),
        description NVARCHAR(500),
        updated_at DATETIME2 DEFAULT GETDATE()
    );
END
GO

-- ========================================
-- 9. 行为明细表 (BehaviorDetail) — 监控帧级数据写入 SQL Server
-- ========================================
IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[BehaviorDetail]') AND type IN (N'U'))
BEGIN
    CREATE TABLE BehaviorDetail (
        id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        classroom_id INT NOT NULL,
        student_id INT NULL,
        session_id NVARCHAR(100) NULL,
        track_id INT NULL,
        recorded_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
        pitch_deg DECIMAL(7,3) NULL,
        yaw_deg DECIMAL(7,3) NULL,
        roll_deg DECIMAL(7,3) NULL,
        face_x INT NULL,
        face_y INT NULL,
        face_w INT NULL,
        face_h INT NULL,
        state_type NVARCHAR(50) NULL,
        attention_score DECIMAL(5,2) NOT NULL,
        attention_level NVARCHAR(12) NOT NULL,
        expression_type NVARCHAR(40) NOT NULL,
        posture_type NVARCHAR(40) NOT NULL,
        confidence DECIMAL(6,4) NULL,
        CONSTRAINT FK_BehaviorDetail_Classroom FOREIGN KEY (classroom_id) REFERENCES Classrooms(id),
        CONSTRAINT FK_BehaviorDetail_Student FOREIGN KEY (student_id) REFERENCES Students(id)
    );

    CREATE INDEX idx_behavior_class_time ON BehaviorDetail(classroom_id, recorded_at);
    CREATE INDEX idx_behavior_session ON BehaviorDetail(session_id);
    CREATE INDEX idx_behavior_student_time ON BehaviorDetail(student_id, recorded_at);
    -- 复合索引优化行为数据查询
    CREATE INDEX idx_behavior_composite_1 ON BehaviorDetail(classroom_id, student_id, recorded_at);
    CREATE INDEX idx_behavior_composite_2 ON BehaviorDetail(session_id, recorded_at, attention_level);
    CREATE INDEX idx_behavior_composite_3 ON BehaviorDetail(attention_level, recorded_at);
END
GO

-- ========================================
-- 10. 日级专注统计 (FocusStatDaily) — 由 BehaviorDetail 汇总写入 SQL Server
-- ========================================
IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[FocusStatDaily]') AND type IN (N'U'))
BEGIN
    CREATE TABLE FocusStatDaily (
        id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        classroom_id INT NOT NULL,
        student_id INT NOT NULL,
        stat_date DATE NOT NULL,
        behavior_samples INT NOT NULL DEFAULT 0,
        attention_samples INT NOT NULL DEFAULT 0,
        avg_attention_score DECIMAL(5,2) NULL,
        high_count INT NOT NULL DEFAULT 0,
        medium_count INT NOT NULL DEFAULT 0,
        low_count INT NOT NULL DEFAULT 0,
        focus_rate DECIMAL(5,2) NULL,
        anomaly_count INT NOT NULL DEFAULT 0,
        updated_at DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME(),
        CONSTRAINT UX_FocusStatDaily UNIQUE (classroom_id, student_id, stat_date),
        CONSTRAINT FK_FocusStatDaily_Classroom FOREIGN KEY (classroom_id) REFERENCES Classrooms(id),
        CONSTRAINT FK_FocusStatDaily_Student FOREIGN KEY (student_id) REFERENCES Students(id)
    );
    CREATE INDEX idx_focusstat_class_date ON FocusStatDaily(classroom_id, stat_date);
END
GO

-- ========================================
-- 11. 课程表 (ClassSchedules) — 教师周课表，绑定班级用于下钻专注度
-- ========================================
IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[ClassSchedules]') AND type IN (N'U'))
BEGIN
    CREATE TABLE ClassSchedules (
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
        CONSTRAINT FK_ClassSchedules_Teacher FOREIGN KEY (teacher_id) REFERENCES Users(id),
        CONSTRAINT FK_ClassSchedules_Classroom FOREIGN KEY (classroom_id) REFERENCES Classrooms(id),
        CONSTRAINT CK_ClassSchedules_Weekday CHECK (weekday BETWEEN 1 AND 7),
        CONSTRAINT CK_ClassSchedules_Sections CHECK (
            section_start BETWEEN 1 AND 12
            AND section_end BETWEEN section_start AND 12
        )
    );
    CREATE INDEX idx_schedules_teacher ON ClassSchedules(teacher_id, weekday, section_start);
    CREATE INDEX idx_schedules_classroom ON ClassSchedules(classroom_id);
END
GO

-- ========================================
-- 12. 课堂互动 (ClassInteractions / InteractionQuestions / InteractionResponses)
-- 课堂问答互动，不计入专注度，单独累计互动分
-- ========================================
IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[ClassInteractions]') AND type IN (N'U'))
BEGIN
    CREATE TABLE ClassInteractions (
        id INT IDENTITY(1,1) PRIMARY KEY,
        teacher_id INT NOT NULL,
        schedule_id INT NULL,
        classroom_id INT NOT NULL,
        title NVARCHAR(100) NOT NULL,
        interaction_date DATE NOT NULL,
        created_at DATETIME2 NOT NULL DEFAULT GETDATE(),
        updated_at DATETIME2 NOT NULL DEFAULT GETDATE(),
        CONSTRAINT FK_Interactions_Teacher FOREIGN KEY (teacher_id) REFERENCES Users(id),
        CONSTRAINT FK_Interactions_Schedule FOREIGN KEY (schedule_id) REFERENCES ClassSchedules(id),
        CONSTRAINT FK_Interactions_Classroom FOREIGN KEY (classroom_id) REFERENCES Classrooms(id)
    );
    CREATE INDEX idx_interactions_teacher ON ClassInteractions(teacher_id, interaction_date DESC);
    CREATE INDEX idx_interactions_classroom ON ClassInteractions(classroom_id, interaction_date DESC);
END
GO

IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[InteractionQuestions]') AND type IN (N'U'))
BEGIN
    CREATE TABLE InteractionQuestions (
        id INT IDENTITY(1,1) PRIMARY KEY,
        interaction_id INT NOT NULL,
        order_no INT NOT NULL,
        question_type NVARCHAR(10) NOT NULL,
        stem NVARCHAR(500) NOT NULL,
        options NVARCHAR(MAX),
        correct_answer NVARCHAR(200),
        points DECIMAL(5,2) NOT NULL DEFAULT 2,
        weight DECIMAL(4,2) NOT NULL DEFAULT 1,
        created_at DATETIME2 NOT NULL DEFAULT GETDATE(),
        CONSTRAINT FK_Questions_Interaction FOREIGN KEY (interaction_id) REFERENCES ClassInteractions(id),
        CONSTRAINT CK_Questions_Type CHECK (question_type IN ('choice', 'blank', 'poll'))
    );
    CREATE INDEX idx_questions_interaction ON InteractionQuestions(interaction_id, order_no);
END
GO

IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[InteractionResponses]') AND type IN (N'U'))
BEGIN
    CREATE TABLE InteractionResponses (
        id INT IDENTITY(1,1) PRIMARY KEY,
        interaction_id INT NOT NULL,
        question_id INT NOT NULL,
        student_id INT NOT NULL,
        answer NVARCHAR(200),
        is_correct BIT NOT NULL,
        score DECIMAL(5,2) NOT NULL DEFAULT 0,
        responded_at DATETIME2 NOT NULL DEFAULT GETDATE(),
        CONSTRAINT FK_Responses_Interaction FOREIGN KEY (interaction_id) REFERENCES ClassInteractions(id),
        CONSTRAINT FK_Responses_Question FOREIGN KEY (question_id) REFERENCES InteractionQuestions(id),
        CONSTRAINT FK_Responses_Student FOREIGN KEY (student_id) REFERENCES Students(id)
    );
    CREATE INDEX idx_responses_interaction ON InteractionResponses(interaction_id);
    CREATE INDEX idx_responses_student ON InteractionResponses(student_id, responded_at DESC);
END
GO

-- ========================================
-- 13. 性能索引（AttentionData 等热表）
-- ========================================
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_attention_classroom_time' AND object_id = OBJECT_ID('dbo.AttentionData'))
    CREATE INDEX idx_attention_classroom_time ON AttentionData(classroom_id, timestamp);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_attention_classroom_session' AND object_id = OBJECT_ID('dbo.AttentionData'))
    CREATE INDEX idx_attention_classroom_session ON AttentionData(classroom_id, session_id);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_attention_student_time' AND object_id = OBJECT_ID('dbo.AttentionData'))
    CREATE INDEX idx_attention_student_time ON AttentionData(student_id, timestamp);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_behavior_classroom_session_time' AND object_id = OBJECT_ID('dbo.BehaviorDetail'))
    CREATE INDEX idx_behavior_classroom_session_time ON BehaviorDetail(classroom_id, session_id, recorded_at);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_sessions_classroom_start' AND object_id = OBJECT_ID('dbo.ClassSessions'))
    CREATE INDEX idx_sessions_classroom_start ON ClassSessions(classroom_id, start_time DESC);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_interactions_schedule_date' AND object_id = OBJECT_ID('dbo.ClassInteractions'))
    CREATE INDEX idx_interactions_schedule_date ON ClassInteractions(schedule_id, interaction_date);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_responses_interaction_question' AND object_id = OBJECT_ID('dbo.InteractionResponses'))
    CREATE INDEX idx_responses_interaction_question ON InteractionResponses(interaction_id, question_id);
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_responses_interaction_student' AND object_id = OBJECT_ID('dbo.InteractionResponses'))
    CREATE INDEX idx_responses_interaction_student ON InteractionResponses(interaction_id, student_id);
GO

-- ========================================
-- 14. 审计日志（安全与合规）
-- ========================================
IF OBJECT_ID('dbo.AuditLogs', 'U') IS NULL
BEGIN
    CREATE TABLE AuditLogs (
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
    CREATE INDEX idx_audit_created ON AuditLogs(created_at DESC);
    CREATE INDEX idx_audit_teacher ON AuditLogs(teacher_id, created_at DESC);
END
GO

-- ========================================
-- 初始数据: 默认管理员账号-- 密码为 123456 的 SHA256 hash
-- SHA256('123456') = 8d969eef6ecad3c29a3a629280e686cf0c3f5d5a86aff3ca12020c923adc6c92
-- ========================================
IF NOT EXISTS (SELECT * FROM Users WHERE username = 'admin')
BEGIN
    INSERT INTO Users (username, password_hash, real_name, role, email)
    VALUES ('admin', '8d969eef6ecad3c29a3a629280e686cf0c3f5d5a86aff3ca12020c923adc6c92', '系统管理员', 'admin', 'admin@classroom.edu');
END
GO

PRINT '数据库 Schema 创建完成!';
