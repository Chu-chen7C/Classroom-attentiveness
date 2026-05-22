-- ============================================================
-- 一次性删除已废弃的答题相关表（SQL Server）
-- 执行前请备份数据库。若表不存在，对应语句可忽略或手动注释。
-- 顺序：先删子表 StudentAnswers，再删 Quizzes。
-- ============================================================

IF OBJECT_ID(N'dbo.StudentAnswers', N'U') IS NOT NULL
BEGIN
    DROP TABLE dbo.StudentAnswers;
    PRINT N'已删除表 StudentAnswers';
END
ELSE
    PRINT N'表 StudentAnswers 不存在，跳过';

IF OBJECT_ID(N'dbo.Quizzes', N'U') IS NOT NULL
BEGIN
    DROP TABLE dbo.Quizzes;
    PRINT N'已删除表 Quizzes';
END
ELSE
    PRINT N'表 Quizzes 不存在，跳过';

GO
