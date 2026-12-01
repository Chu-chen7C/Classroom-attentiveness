-- ========================================
-- 010 数据源统一：AttentionData 变为兼容视图
-- 背景：BehaviorDetail 是唯一事实源（UTC），AttentionData 为历史本地时间表。
-- 方案：
--   1) 旧表重命名为 AttentionDataArchive（只读归档）
--   2) 同名视图 = BehaviorDetail（换算本地时间）+ 归档中未被 BehaviorDetail 覆盖的旧行
--   3) 新监控只写 BehaviorDetail；旧接口改用归档表或直接弃用
-- ========================================
USE ClassroomAttention;
GO

IF OBJECT_ID('dbo.AttentionData', 'U') IS NOT NULL
    EXEC sp_rename 'dbo.AttentionData', 'AttentionDataArchive';
GO

IF OBJECT_ID('dbo.AttentionData', 'V') IS NULL
BEGIN
    EXEC('
    CREATE VIEW dbo.AttentionData AS
    SELECT bd.id,
           bd.classroom_id,
           bd.student_id,
           bd.session_id,
           bd.expression_type,
           CAST(NULL AS DECIMAL(5,2)) AS expression_score,
           bd.posture_type,
           CAST(NULL AS DECIMAL(5,2)) AS posture_score,
           bd.attention_score,
           bd.attention_level,
           bd.confidence,
           DATEADD(minute, 480, bd.recorded_at) AS timestamp
    FROM dbo.BehaviorDetail bd
    WHERE bd.student_id IS NOT NULL
    UNION ALL
    SELECT a.id,
           a.classroom_id,
           a.student_id,
           a.session_id,
           a.expression_type,
           a.expression_score,
           a.posture_type,
           a.posture_score,
           a.attention_score,
           a.attention_level,
           a.confidence,
           a.timestamp
    FROM dbo.AttentionDataArchive a
    WHERE a.session_id IS NULL
       OR a.session_id = ''''
       OR NOT EXISTS (
              SELECT 1 FROM dbo.BehaviorDetail b WHERE b.session_id = a.session_id
          )
    ');
END
GO

PRINT 'AttentionData is now a compatibility view over BehaviorDetail.';
GO
