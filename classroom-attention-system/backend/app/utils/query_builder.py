"""
安全的 SQL 查询构建器
提供安全的动态 SQL 查询构建功能，防止 SQL 注入
"""
from typing import List, Tuple, Any, Optional

from app.services.attention_scoring import (
    sql_count_high,
    sql_count_low,
    sql_count_medium,
    sql_rate_high,
    sql_rate_low,
    sql_rate_medium,
)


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
        self.base_query = base_query
        self.conditions: List[str] = []
        self.params: List[Any] = []

    def add_condition(self, key: str, value: Any) -> 'QueryBuilder':
        if key not in self.ALLOWED_CONDITIONS:
            raise ValueError(f'不允许的查询条件: {key}')

        if key == 'days':
            self.conditions.append(self.ALLOWED_CONDITIONS[key])
            self.params.append(value)
        else:
            self.conditions.append(self.ALLOWED_CONDITIONS[key])
            self.params.append(value)

        return self

    def add_custom_condition(self, condition: str, value: Any) -> 'QueryBuilder':
        if '--' in condition or ';' in condition:
            raise ValueError(f'自定义条件包含不安全字符: {condition}')

        self.conditions.append(condition)
        self.params.append(value)
        return self

    def build(self) -> Tuple[str, Tuple[Any, ...]]:
        where_clause = ''
        if self.conditions:
            where_clause = ' AND '.join(self.conditions)
        else:
            where_clause = '1=1'

        final_query = self.base_query.replace('{where}', where_clause)
        return final_query, tuple(self.params)

    def reset(self) -> 'QueryBuilder':
        self.conditions = []
        self.params = []
        return self


class TimelineQueryBuilder:
    """
    监控历史时间线查询（BehaviorDetail + AttentionData，与 monitor_persist 一致）。
    """

    @staticmethod
    def build_timeline_query(
        classroom_id: int,
        student_id: Optional[int] = None,
        days: int = 7
    ) -> Tuple[str, Tuple[Any, ...]]:
        params: List[Any] = [classroom_id, days]
        student_filter = ''
        if student_id:
            student_filter = ' AND bd.student_id = ?'
            params.append(student_id)

        query = f"""
            SELECT bd.id, bd.student_id,
                   COALESCE(bd.state_type, 'looking_forward') AS state_type,
                   bd.attention_score,
                   bd.confidence,
                   bd.recorded_at AS start_time,
                   CAST(NULL AS DATETIME2) AS end_time,
                   0 AS duration_seconds,
                   CAST(NULL AS NVARCHAR(200)) AS state_details
            FROM BehaviorDetail bd
            WHERE bd.classroom_id = ?
              AND bd.student_id IS NOT NULL
              AND bd.recorded_at >= DATEADD(day, -?, SYSUTCDATETIME())
              {student_filter}
            ORDER BY bd.recorded_at DESC
        """
        return query, tuple(params)

    @staticmethod
    def build_summary_query(
        classroom_id: int,
        student_id: Optional[int] = None,
        days: int = 7
    ) -> Tuple[str, Tuple[Any, ...]]:
        params: List[Any] = [classroom_id, days]
        student_filter = ''
        if student_id:
            student_filter = ' AND ad.student_id = ?'
            params.append(student_id)

        query = f"""
            SELECT COUNT(*) AS total_records,
                   AVG(ad.attention_score) AS avg_score,
                   {sql_rate_high('ad.attention_score')} AS high_rate,
                   {sql_rate_medium('ad.attention_score')} AS medium_rate,
                   {sql_rate_low('ad.attention_score')} AS low_rate
            FROM AttentionData ad
            WHERE ad.classroom_id = ?
              AND ad.timestamp >= DATEADD(day, -?, GETDATE())
              {student_filter}
        """
        return query, tuple(params)

    @staticmethod
    def build_state_distribution_query(
        classroom_id: int,
        student_id: Optional[int] = None,
        days: int = 7
    ) -> Tuple[str, Tuple[Any, ...]]:
        params: List[Any] = [classroom_id, days]
        student_filter = ''
        if student_id:
            student_filter = ' AND bd.student_id = ?'
            params.append(student_id)

        query = f"""
            SELECT COALESCE(bd.state_type, 'looking_forward') AS state_type,
                   COUNT(*) AS count,
                   AVG(bd.attention_score) AS avg_score
            FROM BehaviorDetail bd
            WHERE bd.classroom_id = ?
              AND bd.student_id IS NOT NULL
              AND bd.recorded_at >= DATEADD(day, -?, SYSUTCDATETIME())
              {student_filter}
            GROUP BY COALESCE(bd.state_type, 'looking_forward')
            ORDER BY count DESC
        """
        return query, tuple(params)


class SessionQueryBuilder:
    """会话查询构建器（ClassSessions + AttentionData / BehaviorDetail）。"""

    @staticmethod
    def build_sessions_query(
        classroom_id: int,
        days: int = 30,
        limit: int = 30,
    ) -> Tuple[str, Tuple[Any, ...]]:
        limit = max(1, min(int(limit), 200))
        query = """
            SELECT TOP (?) cs.id, cs.session_id, cs.classroom_id, c.name as classroom_name,
                   cs.start_time, cs.end_time, cs.status,
                   cs.total_records, cs.avg_attention_score,
                   cs.high_attention_rate, cs.medium_attention_rate, cs.low_attention_rate
            FROM ClassSessions cs
            JOIN Classrooms c ON c.id = cs.classroom_id
            WHERE cs.classroom_id = ?
              AND cs.start_time >= DATEADD(day, -?, GETDATE())
            ORDER BY cs.start_time DESC
        """
        return query, (limit, classroom_id, days)

    @staticmethod
    def build_session_students_query(
        classroom_id: int,
        session_id: Optional[str] = None
    ) -> Tuple[str, Tuple[Any, ...]]:
        if session_id:
            query = f"""
                SELECT s.student_number, s.real_name,
                       AVG(ad.attention_score) AS avg_score,
                       COUNT(*) AS record_count,
                       {sql_count_high('ad.attention_score')} AS high_count,
                       {sql_count_medium('ad.attention_score')} AS medium_count,
                       {sql_count_low('ad.attention_score')} AS low_count
                FROM AttentionData ad
                JOIN Students s ON s.id = ad.student_id
                WHERE ad.classroom_id = ?
                  AND ad.session_id = ?
                GROUP BY s.student_number, s.real_name
                ORDER BY avg_score DESC
            """
            return query, (classroom_id, session_id)

        query = f"""
            SELECT s.student_number, s.real_name,
                   AVG(ad.attention_score) AS avg_score,
                   COUNT(*) AS record_count,
                   {sql_count_high('ad.attention_score')} AS high_count,
                   {sql_count_medium('ad.attention_score')} AS medium_count,
                   {sql_count_low('ad.attention_score')} AS low_count
            FROM AttentionData ad
            JOIN Students s ON s.id = ad.student_id
            WHERE ad.classroom_id = ?
            GROUP BY s.student_number, s.real_name
            ORDER BY avg_score DESC
        """
        return query, (classroom_id,)
