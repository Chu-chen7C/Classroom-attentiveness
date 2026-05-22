USE ClassroomAttention;
GO

SET NOCOUNT ON;

DECLARE @KeepUsername NVARCHAR(100) = N'$(KeepUsername)';
DECLARE @DoDelete BIT = CASE WHEN '$(DoDelete)' IN ('1', 'true', 'TRUE') THEN 1 ELSE 0 END;
DECLARE @KeepTeacherId INT;

SELECT @KeepTeacherId = id
FROM Users
WHERE username = @KeepUsername
  AND role = 'teacher';

IF @KeepTeacherId IS NULL
BEGIN
    RAISERROR(N'未找到教师账号: %s', 16, 1, @KeepUsername);
    RETURN;
END;

PRINT N'==============================================';
PRINT N'按教师账号保留数据清理脚本';
PRINT N'保留教师账号: ' + @KeepUsername + N' (id=' + CAST(@KeepTeacherId AS NVARCHAR(20)) + N')';
PRINT N'执行模式: ' + CASE WHEN @DoDelete = 1 THEN N'删除模式' ELSE N'预览模式(不删除)' END;
PRINT N'==============================================';

IF OBJECT_ID('tempdb..#KeepClassrooms') IS NOT NULL DROP TABLE #KeepClassrooms;
IF OBJECT_ID('tempdb..#KeepStudents') IS NOT NULL DROP TABLE #KeepStudents;
IF OBJECT_ID('tempdb..#DeleteClassrooms') IS NOT NULL DROP TABLE #DeleteClassrooms;
IF OBJECT_ID('tempdb..#DeleteStudents') IS NOT NULL DROP TABLE #DeleteStudents;

SELECT id INTO #KeepClassrooms
FROM Classrooms
WHERE teacher_id = @KeepTeacherId;

SELECT s.id INTO #KeepStudents
FROM Students s
JOIN #KeepClassrooms kc ON kc.id = s.classroom_id;

SELECT id INTO #DeleteClassrooms
FROM Classrooms
WHERE id NOT IN (SELECT id FROM #KeepClassrooms);

SELECT s.id INTO #DeleteStudents
FROM Students s
WHERE s.id NOT IN (SELECT id FROM #KeepStudents);

-- 预览统计
SELECT N'PREVIEW_BehaviorDetail' AS item, COUNT(*) AS rows_to_delete
FROM BehaviorDetail
WHERE classroom_id IN (SELECT id FROM #DeleteClassrooms)
   OR (student_id IS NOT NULL AND student_id IN (SELECT id FROM #DeleteStudents))
UNION ALL
SELECT N'PREVIEW_AttentionData', COUNT(*)
FROM AttentionData
WHERE classroom_id IN (SELECT id FROM #DeleteClassrooms)
   OR student_id IN (SELECT id FROM #DeleteStudents)
UNION ALL
SELECT N'PREVIEW_FocusStatDaily', COUNT(*)
FROM FocusStatDaily
WHERE classroom_id IN (SELECT id FROM #DeleteClassrooms)
   OR student_id IN (SELECT id FROM #DeleteStudents)
UNION ALL
SELECT N'PREVIEW_AttentionStateTimeline', COUNT(*)
FROM AttentionStateTimeline
WHERE classroom_id IN (SELECT id FROM #DeleteClassrooms)
   OR student_id IN (SELECT id FROM #DeleteStudents)
UNION ALL
SELECT N'PREVIEW_InteractionSuggestions', COUNT(*)
FROM InteractionSuggestions
WHERE classroom_id IN (SELECT id FROM #DeleteClassrooms)
UNION ALL
SELECT N'PREVIEW_ClassSessions', COUNT(*)
FROM ClassSessions
WHERE classroom_id IN (SELECT id FROM #DeleteClassrooms)
UNION ALL
SELECT N'PREVIEW_Students', COUNT(*)
FROM Students
WHERE id IN (SELECT id FROM #DeleteStudents)
UNION ALL
SELECT N'PREVIEW_Classrooms', COUNT(*)
FROM Classrooms
WHERE id IN (SELECT id FROM #DeleteClassrooms);

IF @DoDelete = 0
BEGIN
    PRINT N'预览完成。当前为预览模式，未执行任何删除。';
    RETURN;
END;

BEGIN TRY
    BEGIN TRANSACTION;

    DELETE FROM BehaviorDetail
    WHERE classroom_id IN (SELECT id FROM #DeleteClassrooms)
       OR (student_id IS NOT NULL AND student_id IN (SELECT id FROM #DeleteStudents));

    DELETE FROM AttentionData
    WHERE classroom_id IN (SELECT id FROM #DeleteClassrooms)
       OR student_id IN (SELECT id FROM #DeleteStudents);

    DELETE FROM FocusStatDaily
    WHERE classroom_id IN (SELECT id FROM #DeleteClassrooms)
       OR student_id IN (SELECT id FROM #DeleteStudents);

    DELETE FROM AttentionStateTimeline
    WHERE classroom_id IN (SELECT id FROM #DeleteClassrooms)
       OR student_id IN (SELECT id FROM #DeleteStudents);

    DELETE FROM InteractionSuggestions
    WHERE classroom_id IN (SELECT id FROM #DeleteClassrooms);

    DELETE FROM ClassSessions
    WHERE classroom_id IN (SELECT id FROM #DeleteClassrooms);

    DELETE FROM Students
    WHERE id IN (SELECT id FROM #DeleteStudents);

    DELETE FROM Classrooms
    WHERE id IN (SELECT id FROM #DeleteClassrooms);

    COMMIT TRANSACTION;
    PRINT N'删除执行完成并已提交。';
END TRY
BEGIN CATCH
    IF @@TRANCOUNT > 0
        ROLLBACK TRANSACTION;

    DECLARE @ErrMsg NVARCHAR(4000) = ERROR_MESSAGE();
    DECLARE @ErrLine INT = ERROR_LINE();
    RAISERROR(N'删除失败，已回滚。错误行:%d, 错误:%s', 16, 1, @ErrLine, @ErrMsg);
    RETURN;
END CATCH;

-- 删除后核验
SELECT N'REMAIN_Users' AS item, COUNT(*) AS rows_count FROM Users
UNION ALL SELECT N'REMAIN_Classrooms', COUNT(*) FROM Classrooms
UNION ALL SELECT N'REMAIN_Students', COUNT(*) FROM Students
UNION ALL SELECT N'REMAIN_ClassSessions', COUNT(*) FROM ClassSessions
UNION ALL SELECT N'REMAIN_AttentionData', COUNT(*) FROM AttentionData
UNION ALL SELECT N'REMAIN_BehaviorDetail', COUNT(*) FROM BehaviorDetail
UNION ALL SELECT N'REMAIN_FocusStatDaily', COUNT(*) FROM FocusStatDaily
UNION ALL SELECT N'REMAIN_AttentionStateTimeline', COUNT(*) FROM AttentionStateTimeline
UNION ALL SELECT N'REMAIN_InteractionSuggestions', COUNT(*) FROM InteractionSuggestions;

SELECT c.id, c.name, c.teacher_id
FROM Classrooms c
WHERE c.teacher_id = @KeepTeacherId
ORDER BY c.id;
