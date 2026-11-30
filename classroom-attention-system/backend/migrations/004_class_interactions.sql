-- ========================================
-- 004 课堂互动 (ClassInteractions / InteractionQuestions / InteractionResponses)
-- 课堂问答互动：不计入专注度，单独累计「互动分」
-- ========================================
USE ClassroomAttention;
GO

IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[ClassInteractions]') AND type IN (N'U'))
BEGIN
    CREATE TABLE dbo.ClassInteractions (
        id INT IDENTITY(1,1) PRIMARY KEY,
        teacher_id INT NOT NULL,
        schedule_id INT NULL,              -- 关联课表（可选，便于按课程回看）
        classroom_id INT NOT NULL,
        title NVARCHAR(100) NOT NULL,
        interaction_date DATE NOT NULL,
        created_at DATETIME2 NOT NULL DEFAULT GETDATE(),
        updated_at DATETIME2 NOT NULL DEFAULT GETDATE(),
        CONSTRAINT FK_Interactions_Teacher FOREIGN KEY (teacher_id) REFERENCES dbo.Users(id),
        CONSTRAINT FK_Interactions_Schedule FOREIGN KEY (schedule_id) REFERENCES dbo.ClassSchedules(id),
        CONSTRAINT FK_Interactions_Classroom FOREIGN KEY (classroom_id) REFERENCES dbo.Classrooms(id)
    );
    CREATE INDEX idx_interactions_teacher ON dbo.ClassInteractions(teacher_id, interaction_date DESC);
    CREATE INDEX idx_interactions_classroom ON dbo.ClassInteractions(classroom_id, interaction_date DESC);
END
GO

IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[InteractionQuestions]') AND type IN (N'U'))
BEGIN
    CREATE TABLE dbo.InteractionQuestions (
        id INT IDENTITY(1,1) PRIMARY KEY,
        interaction_id INT NOT NULL,
        order_no INT NOT NULL,
        question_type NVARCHAR(10) NOT NULL,   -- choice / blank
        stem NVARCHAR(500) NOT NULL,
        options NVARCHAR(MAX),                 -- JSON 数组（选择题）
        correct_answer NVARCHAR(200),          -- 选择题存选项 key(A/B/...)，填空题存文本
        points DECIMAL(5,2) NOT NULL DEFAULT 2,
        weight DECIMAL(4,2) NOT NULL DEFAULT 1,
        created_at DATETIME2 NOT NULL DEFAULT GETDATE(),
        CONSTRAINT FK_Questions_Interaction FOREIGN KEY (interaction_id)
            REFERENCES dbo.ClassInteractions(id),
        CONSTRAINT CK_Questions_Type CHECK (question_type IN ('choice', 'blank'))
    );
    CREATE INDEX idx_questions_interaction ON dbo.InteractionQuestions(interaction_id, order_no);
END
GO

IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[InteractionResponses]') AND type IN (N'U'))
BEGIN
    CREATE TABLE dbo.InteractionResponses (
        id INT IDENTITY(1,1) PRIMARY KEY,
        interaction_id INT NOT NULL,
        question_id INT NOT NULL,
        student_id INT NOT NULL,
        answer NVARCHAR(200),
        is_correct BIT NOT NULL,
        score DECIMAL(5,2) NOT NULL DEFAULT 0,
        responded_at DATETIME2 NOT NULL DEFAULT GETDATE(),
        CONSTRAINT FK_Responses_Interaction FOREIGN KEY (interaction_id)
            REFERENCES dbo.ClassInteractions(id),
        CONSTRAINT FK_Responses_Question FOREIGN KEY (question_id)
            REFERENCES dbo.InteractionQuestions(id),
        CONSTRAINT FK_Responses_Student FOREIGN KEY (student_id)
            REFERENCES dbo.Students(id)
    );
    CREATE INDEX idx_responses_interaction ON dbo.InteractionResponses(interaction_id);
    CREATE INDEX idx_responses_student ON dbo.InteractionResponses(student_id, responded_at DESC);
END
GO

PRINT 'ClassInteractions migration applied (if missing).';
GO
