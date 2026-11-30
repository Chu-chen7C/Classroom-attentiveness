-- ========================================
-- 005 课堂互动新增「投票」题型 (poll)
-- 投票不计对错、不计分，仅统计各选项票数
-- ========================================
USE ClassroomAttention;
GO

IF EXISTS (SELECT * FROM sys.check_constraints WHERE name = 'CK_Questions_Type')
BEGIN
    ALTER TABLE dbo.InteractionQuestions DROP CONSTRAINT CK_Questions_Type;
END
GO

ALTER TABLE dbo.InteractionQuestions
    ADD CONSTRAINT CK_Questions_Type CHECK (question_type IN ('choice', 'blank', 'poll'));
GO

PRINT 'Interaction poll type enabled.';
GO
