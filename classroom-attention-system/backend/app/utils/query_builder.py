"""
安全的 SQL 查询构建器
提供安全的动态 SQL 查询构建功能，防止 SQL 注入
"""
from typing import List, Tuple, Any, Optional


class QueryBuilder:
    """
    安全的 SQL 查询构建器

    使用白名单验证查询条件，防止 SQL 注入
    """

    # 允许的查询条件白名单
    ALLOWED_CONDITIONS = {
        'classroom_id': 'classroom_id = ?',
        'student_id': 'student_id = ?',
        'session_id': 'session_id = ?',
        'state_type': 'state_type = ?',
        'start_time': 'start_time >= ?',
        'end_time': 'end_time <= ?',
        'days': "start_time >= DATEADD(day, -?, GETDATE())",
    }

    def __init__(self, base_query: str):
        """
        初始化查询构建器

        Args:
            base_query: 基础 SQL 查询（包含 WHERE 占位符）
        """
        self.base_query = base_query
        self.conditions: List[str] = []
        self.params: List[Any] = []

    def add_condition(self, key: str, value: Any) -> 'QueryBuilder':
        """
        添加查询条件（白名单验证）

        Args:
            key: 条件键名
            value: 条件值

        Returns:
            自身，支持链式调用

        Raises:
            ValueError: 如果条件键不在白名单中
        """
        if key not in self.ALLOWED_CONDITIONS:
            raise ValueError(f'不允许的查询条件: {key}')

        # 特殊处理 'days' 参数（在条件字符串中已有占位符）
        if key == 'days':
            self.conditions.append(self.ALLOWED_CONDITIONS[key])
            self.params.append(value)
        else:
            self.conditions.append(self.ALLOWED_CONDITIONS[key])
            self.params.append(value)

        return self

    def add_custom_condition(self, condition: str, value: Any) -> 'QueryBuilder':
        """
        添加自定义条件（谨慎使用，确保条件字符串安全）

        Args:
            condition: SQL 条件字符串（必须是硬编码的）
            value: 条件值

        Returns:
            自身，支持链式调用
        """
        # 基本安全检查：确保条件只包含安全的 SQL 片段
        if '--' in condition or ';' in condition:
            raise ValueError(f'自定义条件包含不安全字符: {condition}')

        self.conditions.append(condition)
        self.params.append(value)
        return self

    def build(self) -> Tuple[str, Tuple[Any, ...]]:
        """
        构建最终查询

        Returns:
            (SQL 查询字符串, 参数元组)
        """
        where_clause = ''
        if self.conditions:
            where_clause = ' AND '.join(self.conditions)
        else:
            where_clause = '1=1'  # 默认条件，总是为真

        final_query = self.base_query.replace('{where}', where_clause)
        return final_query, tuple(self.params)

    def reset(self) -> 'QueryBuilder':
        """
        重置构建器状态

        Returns:
            自身
        """
        self.conditions = []
        self.params = []
        return self


class TimelineQueryBuilder:
    """
    专注度时间线查询构建器

    专用于 AttentionStateTimeline 表的查询
    """

    @staticmethod
    def build_timeline_query(
        classroom_id: int,
        student_id: Optional[int] = None,
        days: int = 7
    ) -> Tuple[str, Tuple[Any, ...]]:
        """
        构建时间线查询

        Args:
            classroom_id: 教室ID
            student_id: 学生ID（可选）
            days: 天数

        Returns:
            (SQL 查询字符串, 参数元组)
        """
        base_query = """
            SELECT id, student_id, state_type, attention_score,
                   start_time, end_time, duration_seconds, state_details
            FROM AttentionStateTimeline
            WHERE {where}
            ORDER BY start_time DESC
        """

        builder = QueryBuilder(base_query)
        builder.add_condition('classroom_id', classroom_id)

        if student_id:
            builder.add_condition('student_id', student_id)

        builder.add_condition('days', days)

        return builder.build()

    @staticmethod
    def build_summary_query(
        classroom_id: int,
        student_id: Optional[int] = None,
        days: int = 7
    ) -> Tuple[str, Tuple[Any, ...]]:
        """
        构建统计摘要查询

        Args:
            classroom_id: 教室ID
            student_id: 学生ID（可选）
            days: 天数

        Returns:
            (SQL 查询字符串, 参数元组)
        """
        base_query = """
            SELECT COUNT(*) as total_records,
                   AVG(attention_score) as avg_score,
                   SUM(CASE WHEN attention_score >= 7 THEN 1 ELSE 0 END) * 100.0 /
                       NULLIF(COUNT(*), 0) as high_rate,
                   SUM(CASE WHEN attention_score >= 4 AND attention_score < 7 THEN 1 ELSE 0 END) * 100.0 /
                       NULLIF(COUNT(*), 0) as medium_rate,
                   SUM(CASE WHEN attention_score < 4 THEN 1 ELSE 0 END) * 100.0 /
                       NULLIF(COUNT(*), 0) as low_rate
            FROM AttentionStateTimeline
            WHERE {where}
        """

        builder = QueryBuilder(base_query)
        builder.add_condition('classroom_id', classroom_id)

        if student_id:
            builder.add_condition('student_id', student_id)

        builder.add_condition('days', days)

        return builder.build()

    @staticmethod
    def build_state_distribution_query(
        classroom_id: int,
        student_id: Optional[int] = None,
        days: int = 7
    ) -> Tuple[str, Tuple[Any, ...]]:
        """
        构建状态分布查询

        Args:
            classroom_id: 教室ID
            student_id: 学生ID（可选）
            days: 天数

        Returns:
            (SQL 查询字符串, 参数元组)
        """
        base_query = """
            SELECT state_type, COUNT(*) as count,
                   AVG(attention_score) as avg_score
            FROM AttentionStateTimeline
            WHERE {where}
            GROUP BY state_type
            ORDER BY count DESC
        """

        builder = QueryBuilder(base_query)
        builder.add_condition('classroom_id', classroom_id)

        if student_id:
            builder.add_condition('student_id', student_id)

        builder.add_condition('days', days)

        return builder.build()


class SessionQueryBuilder:
    """
    会话查询构建器

    专用于 ClassSessions 表的查询
    """

    @staticmethod
    def build_sessions_query(
        classroom_id: int,
        days: int = 30
    ) -> Tuple[str, Tuple[Any, ...]]:
        """
        构建会话列表查询

        Args:
            classroom_id: 教室ID
            days: 天数

        Returns:
            (SQL 查询字符串, 参数元组)
        """
        query = """
            SELECT cs.id, cs.session_id, cs.classroom_id, c.name as classroom_name,
                   cs.start_time, cs.end_time, cs.status,
                   cs.total_records, cs.avg_attention_score,
                   cs.high_attention_rate, cs.medium_attention_rate, cs.low_attention_rate
            FROM ClassSessions cs
            JOIN Classrooms c ON c.id = cs.classroom_id
            WHERE cs.classroom_id = ?
              AND cs.start_time >= DATEADD(day, -?, GETDATE())
            ORDER BY cs.start_time DESC
        """
        return query, (classroom_id, days)

    @staticmethod
    def build_session_students_query(
        classroom_id: int,
        session_id: Optional[str] = None
    ) -> Tuple[str, Tuple[Any, ...]]:
        """
        构建会话学生统计查询

        Args:
            classroom_id: 教室ID
            session_id: 会话ID（可选）

        Returns:
            (SQL 查询字符串, 参数元组)
        """
        if session_id:
            query = """
                SELECT s.student_number, s.real_name,
                       AVG(tl.attention_score) as avg_score,
                       COUNT(*) as record_count,
                       SUM(CASE WHEN tl.attention_score >= 7 THEN 1 ELSE 0 END) as high_count,
                       SUM(CASE WHEN tl.attention_score >= 4 AND tl.attention_score < 7 THEN 1 ELSE 0 END) as medium_count,
                       SUM(CASE WHEN tl.attention_score < 4 THEN 1 ELSE 0 END) as low_count
                FROM AttentionStateTimeline tl
                JOIN Students s ON s.id = tl.student_id
                WHERE tl.classroom_id = ?
                  AND tl.session_id = ?
                GROUP BY s.student_number, s.real_name
                ORDER BY avg_score DESC
            """
            return query, (classroom_id, session_id)
        else:
            query = """
                SELECT s.student_number, s.real_name,
                       AVG(tl.attention_score) as avg_score,
                       COUNT(*) as record_count,
                       SUM(CASE WHEN tl.attention_score >= 7 THEN 1 ELSE 0 END) as high_count,
                       SUM(CASE WHEN tl.attention_score >= 4 AND tl.attention_score < 7 THEN 1 ELSE 0 END) as medium_count,
                       SUM(CASE WHEN tl.attention_score < 4 THEN 1 ELSE 0 END) as low_count
                FROM AttentionStateTimeline tl
                JOIN Students s ON s.id = tl.student_id
                WHERE tl.classroom_id = ?
                GROUP BY s.student_number, s.real_name
                ORDER BY avg_score DESC
            """
            return query, (classroom_id,)
