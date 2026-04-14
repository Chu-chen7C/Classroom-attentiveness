-- Run once on existing SQL Server databases (pyodbc / SSMS).
-- Adds BehaviorDetail for per-frame monitoring persistence.

USE ClassroomAttention;
GO

IF NOT EXISTS (SELECT * FROM sys.objects WHERE object_id = OBJECT_ID(N'[dbo].[BehaviorDetail]') AND type IN (N'U'))
BEGIN
    CREATE TABLE dbo.BehaviorDetail (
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
        CONSTRAINT FK_BehaviorDetail_Classroom FOREIGN KEY (classroom_id) REFERENCES dbo.Classrooms(id),
        CONSTRAINT FK_BehaviorDetail_Student FOREIGN KEY (student_id) REFERENCES dbo.Students(id)
    );
    CREATE INDEX idx_behavior_class_time ON dbo.BehaviorDetail(classroom_id, recorded_at);
    CREATE INDEX idx_behavior_session ON dbo.BehaviorDetail(session_id);
    CREATE INDEX idx_behavior_student_time ON dbo.BehaviorDetail(student_id, recorded_at);
END
GO

PRINT 'BehaviorDetail migration applied (if missing).';
GO
