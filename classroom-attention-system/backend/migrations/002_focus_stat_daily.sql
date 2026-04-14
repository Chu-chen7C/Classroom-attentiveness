USE ClassroomAttention;
GO

IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[FocusStatDaily]') AND type IN (N'U'))
BEGIN
    CREATE TABLE dbo.FocusStatDaily (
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
        CONSTRAINT FK_FocusStatDaily_Classroom FOREIGN KEY (classroom_id) REFERENCES dbo.Classrooms(id),
        CONSTRAINT FK_FocusStatDaily_Student FOREIGN KEY (student_id) REFERENCES dbo.Students(id)
    );
    CREATE INDEX idx_focusstat_class_date ON dbo.FocusStatDaily(classroom_id, stat_date);
END
GO

PRINT 'FocusStatDaily migration applied (if missing).';
GO
