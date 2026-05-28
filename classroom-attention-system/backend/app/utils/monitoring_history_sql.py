"""
SQL helpers for history/review/export queries sourced from monitoring tables
(AttentionData + BehaviorDetail), aligned with monitor_persist and realtime APIs.
"""

# Local session window (AttentionData.timestamp uses GETDATE()).
SESSION_SCOPE_AD = """(
    {alias}.session_id = ?
    OR (
        ({alias}.session_id IS NULL OR {alias}.session_id = '')
        AND {alias}.timestamp >= ?
        AND {alias}.timestamp <= COALESCE(?, GETDATE())
    )
)"""

# UTC behavior rows vs local ClassSessions times.
SESSION_SCOPE_BD = """(
    {alias}.session_id = ?
    OR (
        ({alias}.session_id IS NULL OR {alias}.session_id = '')
        AND {alias}.recorded_at >= DATEADD(minute, DATEDIFF(minute, GETDATE(), GETUTCDATE()), ?)
        AND {alias}.recorded_at <= DATEADD(
            minute, DATEDIFF(minute, GETDATE(), GETUTCDATE()), COALESCE(?, SYSUTCDATETIME())
        )
    )
)"""


def session_scope_ad(alias: str = 'ad') -> str:
    return SESSION_SCOPE_AD.format(alias=alias)


def session_scope_bd(alias: str = 'bd') -> str:
    return SESSION_SCOPE_BD.format(alias=alias)


def session_scope_params(session_id, start_time, end_time):
    """Bind order: session_id, start_time, end_time (for OR branch)."""
    return (session_id, start_time, end_time)


# AttentionData.expression_type -> monitoring state_type (matches frontend STATE_TYPE_MAP).
ATTENTION_EXPR_TO_STATE_SQL = """CASE ad.expression_type
    WHEN N'forward' THEN N'looking_forward'
    WHEN N'smile' THEN N'looking_forward'
    WHEN N'head_down' THEN N'head_down'
    WHEN N'eyes_closed' THEN N'eyes_closed'
    WHEN N'frown' THEN N'frowning'
    WHEN N'mouth_open' THEN N'mouth_open'
    ELSE N'looking_forward'
END"""
