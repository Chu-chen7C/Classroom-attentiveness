-- ========================================
-- 006 性能索引
-- 重点：AttentionData 目前只有主键，按班级/时间/会话查询会全表扫描
-- ========================================
USE ClassroomAttention;
GO

-- AttentionData -------------------------------------------------
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_attention_classroom_time' AND object_id = OBJECT_ID('dbo.AttentionData'))
    CREATE INDEX idx_attention_classroom_time ON dbo.AttentionData(classroom_id, timestamp);
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_attention_classroom_session' AND object_id = OBJECT_ID('dbo.AttentionData'))
    CREATE INDEX idx_attention_classroom_session ON dbo.AttentionData(classroom_id, session_id);
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_attention_student_time' AND object_id = OBJECT_ID('dbo.AttentionData'))
    CREATE INDEX idx_attention_student_time ON dbo.AttentionData(student_id, timestamp);
GO

-- BehaviorDetail ------------------------------------------------
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_behavior_classroom_session_time' AND object_id = OBJECT_ID('dbo.BehaviorDetail'))
    CREATE INDEX idx_behavior_classroom_session_time ON dbo.BehaviorDetail(classroom_id, session_id, recorded_at);
GO

-- ClassSessions -------------------------------------------------
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_sessions_classroom_start' AND object_id = OBJECT_ID('dbo.ClassSessions'))
    CREATE INDEX idx_sessions_classroom_start ON dbo.ClassSessions(classroom_id, start_time DESC);
GO

-- ClassInteractions ---------------------------------------------
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_interactions_schedule_date' AND object_id = OBJECT_ID('dbo.ClassInteractions'))
    CREATE INDEX idx_interactions_schedule_date ON dbo.ClassInteractions(schedule_id, interaction_date);
GO

-- InteractionResponses ------------------------------------------
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_responses_interaction_question' AND object_id = OBJECT_ID('dbo.InteractionResponses'))
    CREATE INDEX idx_responses_interaction_question ON dbo.InteractionResponses(interaction_id, question_id);
GO

IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'idx_responses_interaction_student' AND object_id = OBJECT_ID('dbo.InteractionResponses'))
    CREATE INDEX idx_responses_interaction_student ON dbo.InteractionResponses(interaction_id, student_id);
GO

PRINT 'Performance indexes applied.';
GO
