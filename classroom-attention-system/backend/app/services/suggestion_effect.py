"""干预建议效果自动回收。

执行建议后等待 EVAL_MINUTES 分钟，用执行前 LOOKBACK_MINUTES 与执行后 EVAL_MINUTES
两个窗口的班级平均专注度做对比，写回 before/after/effect。
读取建议列表时惰性触发，不需要额外定时任务。
"""
import logging
from datetime import datetime, timedelta
from typing import Optional, Tuple

from app.database import execute_one, execute_query, execute_update
from app.services.suggestion_service import evaluate_suggestion_effect

logger = logging.getLogger(__name__)

EVAL_MINUTES = 10
LOOKBACK_MINUTES = 10
MIN_SAMPLES = 20


def _utc_offset() -> timedelta:
    return datetime.now() - datetime.utcnow()


def _average_attention(
    classroom_id: int,
    start_local: datetime,
    end_local: datetime,
) -> Tuple[Optional[float], int]:
    """优先 BehaviorDetail（UTC 存储），无数据时回退 AttentionData（本地时间）。"""
    offset = _utc_offset()
    row = execute_one(
        """SELECT AVG(CAST(attention_score AS DECIMAL(9,4))) AS avg_score, COUNT(*) AS c
           FROM BehaviorDetail
           WHERE classroom_id = ? AND recorded_at >= ? AND recorded_at < ?
             AND attention_score IS NOT NULL""",
        (classroom_id, start_local - offset, end_local - offset),
    )
    samples = int((row or {}).get('c') or 0)
    if samples:
        return float(row['avg_score']), samples

    row = execute_one(
        """SELECT AVG(CAST(attention_score AS DECIMAL(9,4))) AS avg_score, COUNT(*) AS c
           FROM AttentionData
           WHERE classroom_id = ? AND timestamp >= ? AND timestamp < ?
             AND attention_score IS NOT NULL""",
        (classroom_id, start_local, end_local),
    )
    samples = int((row or {}).get('c') or 0)
    avg = float(row['avg_score']) if row and row.get('avg_score') is not None else None
    return avg, samples


def evaluate_pending_suggestions(classroom_id: Optional[int] = None, limit: int = 20) -> int:
    """回收已执行且到期的建议效果，返回本次更新的条数。"""
    sql = """SELECT id, classroom_id, executed_at, before_attention_rate
             FROM InteractionSuggestions
             WHERE status = 'executed' AND executed_at IS NOT NULL
               AND (effect IS NULL OR effect = 'pending')
               AND executed_at <= DATEADD(minute, -1 * ?, GETDATE())"""
    params = [EVAL_MINUTES]
    if classroom_id:
        sql += ' AND classroom_id = ?'
        params.append(int(classroom_id))
    sql += ' ORDER BY executed_at DESC'

    rows = execute_query(sql, tuple(params)) or []
    updated = 0
    for row in rows[:limit]:
        executed_at = row['executed_at']
        if not isinstance(executed_at, datetime):
            continue

        after_avg, after_samples = _average_attention(
            int(row['classroom_id']),
            executed_at,
            executed_at + timedelta(minutes=EVAL_MINUTES),
        )
        if after_avg is None or after_samples < MIN_SAMPLES:
            continue

        stored_before = row['before_attention_rate']
        before_avg, before_samples = _average_attention(
            int(row['classroom_id']),
            executed_at - timedelta(minutes=LOOKBACK_MINUTES),
            executed_at,
        )
        before = float(stored_before) if stored_before is not None else before_avg
        if before is None:
            continue

        result = evaluate_suggestion_effect(before, after_avg)
        execute_update(
            """UPDATE InteractionSuggestions
               SET before_attention_rate = COALESCE(before_attention_rate, ?),
                   after_attention_rate = ?, effect = ?
               WHERE id = ?""",
            (round(before, 2), round(after_avg, 2), result['effect'], int(row['id'])),
        )
        updated += 1

    if updated:
        logger.info('[suggestion] auto evaluated %s suggestion(s)', updated)
    return updated
