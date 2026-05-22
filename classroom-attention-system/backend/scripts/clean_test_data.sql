-- ============================================================
-- 清理测试数据和模拟数据脚本
-- 执行前请确保已备份数据库
-- ============================================================

USE ClassroomAttention;
GO

PRINT '开始清理测试数据和模拟数据...';
PRINT '=' * 50;

-- 1. 删除测试用户（保留admin账号）
PRINT '1. 清理测试用户...';
DELETE FROM Users 
WHERE username IN ('testadmin', 'testbot', 'test', 'testuser', 'demo', 'sample')
   OR username LIKE 'test%'
   OR username LIKE 'demo%'
   OR username LIKE 'sample%';
PRINT '   测试用户已清理';

-- 2. 删除测试班级数据
PRINT '2. 清理测试班级...';
DELETE FROM Classrooms 
WHERE name LIKE '%测试%' 
   OR name LIKE '%test%'
   OR name LIKE '%demo%'
   OR name LIKE '%示例%';
PRINT '   测试班级已清理';

-- 3. 删除测试学生数据
PRINT '3. 清理测试学生...';
DELETE FROM Students 
WHERE real_name LIKE '%测试%' 
   OR real_name LIKE '%test%'
   OR real_name LIKE '%demo%'
   OR student_number LIKE 'test%';
PRINT '   测试学生已清理';

-- 4. 删除测试专注度数据（保留真实业务数据）
PRINT '4. 清理测试专注度数据...';
DELETE FROM AttentionData 
WHERE session_id LIKE '%test%'
   OR session_id LIKE '%demo%';
PRINT '   测试专注度数据已清理';

-- 5. 删除测试会话数据
PRINT '5. 清理测试会话...';
DELETE FROM ClassSessions 
WHERE session_id LIKE '%test%'
   OR session_id LIKE '%demo%';
PRINT '   测试会话已清理';

-- 6. 删除测试行为明细数据
PRINT '6. 清理测试行为明细...';
DELETE FROM BehaviorDetail 
WHERE session_id LIKE '%test%'
   OR session_id LIKE '%demo%';
PRINT '   测试行为明细已清理';

-- 7. 删除测试互动建议
PRINT '7. 清理测试互动建议...';
DELETE FROM InteractionSuggestions 
WHERE title LIKE '%测试%'
   OR title LIKE '%test%'
   OR title LIKE '%demo%';
PRINT '   测试互动建议已清理';

-- 8. 清理孤立的关联数据
PRINT '8. 清理孤立数据...';

-- 删除没有对应班级的学生
DELETE FROM Students 
WHERE classroom_id NOT IN (SELECT id FROM Classrooms);

-- 删除没有对应班级的专注度数据
DELETE FROM AttentionData 
WHERE classroom_id NOT IN (SELECT id FROM Classrooms);

-- 删除没有对应学生的专注度数据
DELETE FROM AttentionData 
WHERE student_id NOT IN (SELECT id FROM Students);

-- 删除没有对应班级的会话
DELETE FROM ClassSessions 
WHERE classroom_id NOT IN (SELECT id FROM Classrooms);

-- 删除没有对应班级的行为明细
DELETE FROM BehaviorDetail 
WHERE classroom_id NOT IN (SELECT id FROM Classrooms);

-- 删除没有对应学生的行为明细
DELETE FROM BehaviorDetail 
WHERE student_id IS NOT NULL 
  AND student_id NOT IN (SELECT id FROM Students);

PRINT '   孤立数据已清理';

-- 9. 显示清理后的数据统计
PRINT '';
PRINT '=' * 50;
PRINT '清理完成！当前数据统计：';
PRINT '';

DECLARE @UserCount INT, @ClassroomCount INT, @StudentCount INT;
DECLARE @AttentionCount BIGINT, @SessionCount INT, @BehaviorCount BIGINT;

SELECT @UserCount = COUNT(*) FROM Users;
SELECT @ClassroomCount = COUNT(*) FROM Classrooms;
SELECT @StudentCount = COUNT(*) FROM Students;
SELECT @AttentionCount = COUNT(*) FROM AttentionData;
SELECT @SessionCount = COUNT(*) FROM ClassSessions;
SELECT @BehaviorCount = COUNT(*) FROM BehaviorDetail;

PRINT '用户数量: ' + CAST(@UserCount AS NVARCHAR(10));
PRINT '班级数量: ' + CAST(@ClassroomCount AS NVARCHAR(10));
PRINT '学生数量: ' + CAST(@StudentCount AS NVARCHAR(10));
PRINT '专注度记录: ' + CAST(@AttentionCount AS NVARCHAR(20));
PRINT '会话记录: ' + CAST(@SessionCount AS NVARCHAR(10));
PRINT '行为明细: ' + CAST(@BehaviorCount AS NVARCHAR(20));

PRINT '';
PRINT '注意: admin账号已保留，真实业务数据已保留';
PRINT '=' * 50;
GO
