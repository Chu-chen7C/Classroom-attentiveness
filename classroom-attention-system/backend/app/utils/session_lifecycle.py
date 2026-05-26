"""
Close orphaned ClassSessions and derive review stats from real monitoring tables.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, Optional, Tuple

from app.database import execute_one, execute_update
from app.utils.monitoring_history_sql import (
    session_scope_ad,
    session_scope_bd,
    session_scope_params,
)
from app.services.attention_scoring import sql_count_high, sql_count_medium, sql_count_low

# No writes in this window => session is not truly "in progress".
STALE_SESSION_IDLE_MINUTES = 10


def _scope_params(session_id, start_time, end_time) -> Tuple[Any, ...]:
    return session_scope_params(session_id, start_time, end_time)


def compute_scoped_session_stats(
    classroom_id: int,
    session_id: str,
    start_time,
    end_time,
) -> Dict[str, Any]:
    """Aggregate AttentionData + BehaviorDetail for one ClassSessions row."""
    ad_scope = session_scope_ad('ad')
    bd_scope = session_scope_bd('bd')
    bind = (classroom_id, *_scope_params(session_id, start_time, end_time))

    ad_row = execute_one(
        f"""SELECT COUNT(*) AS attention_count,
                   AVG(ad.attention_score) AS avg_score,
                   MAX(ad.timestamp) AS last_ad_time,
                   {sql_count_high('ad.attention_score')} AS high_count,
                   {sql_count_medium('ad.attention_score')} AS medium_count,
                   {sql_count_low('ad.attention_score')} AS low_count
            FROM AttentionData ad
            WHERE ad.classroom_id = ?
              AND {ad_scope}""",
        bind,
    ) or {}

    bd_row = execute_one(
        f"""SELECT COUNT(*) AS behavior_count,
                   AVG(bd.attention_score) AS avg_bd_score,
                   MAX(bd.recorded_at) AS last_bd_time
            FROM BehaviorDetail bd
            WHERE bd.classroom_id = ?
              AND {bd_scope}""",
        bind,
    ) or {}

    attention_count = int(ad_row.get('attention_count') or 0)
    behavior_count = int(bd_row.get('behavior_count') or 0)
    total = attention_count if attention_count > 0 else behavior_count

    avg_score = ad_row.get('avg_score')
    if avg_score is None and behavior_count > 0:
        avg_score = bd_row.get('avg_bd_score')

    high = int(ad_row.get('high_count') or 0)
    medium = int(ad_row.get('medium_count') or 0)
    low = int(ad_row.get('low_count') or 0)
    level_total = high + medium + low
    if level_total <= 0 and behavior_count > 0:
        level_total = behavior_count

    def _rate(n: int) -> float:
        return round(n * 100.0 / level_total, 2) if level_total > 0 else 0.0

    last_ad = ad_row.get('last_ad_time')
    last_bd = bd_row.get('last_bd_time')
    last_activity = last_ad if last_ad and (not last_bd or last_ad >= last_bd) else last_bd
    if last_ad and last_bd:
        last_activity = max(last_ad, last_bd)

    return {
        'totalRecords': total,
        'attentionCount': attention_count,
        'behaviorCount': behavior_count,
        'avgScore': round(float(avg_score), 2) if avg_score is not None else 0.0,
        'highRate': _rate(high),
        'mediumRate': _rate(medium),
        'lowRate': _rate(low),
        'lastActivity': last_activity,
        'hasData': attention_count > 0 or behavior_count > 0,
    }


def session_should_be_active(
    db_status: str,
    start_time,
    last_activity,
    *,
    idle_minutes: int = STALE_SESSION_IDLE_MINUTES,
) -> bool:
    if db_status != 'active':
        return False
    now = datetime.now()
    cutoff = now - timedelta(minutes=idle_minutes)
    if last_activity is None:
        if start_time and start_time < cutoff:
            return False
        return True
    try:
        return last_activity >= cutoff
    except TypeError:
        return False


def finalize_orphan_sessions(
    classroom_id: int,
    *,
    idle_minutes: int = STALE_SESSION_IDLE_MINUTES,
) -> int:
    """Persist 'ended' for active sessions with no recent monitoring writes."""
    from app.database import execute_query

    rows = execute_query(
        """SELECT session_id, start_time, end_time, status
           FROM ClassSessions
           WHERE classroom_id = ? AND status = 'active'""",
        (classroom_id,),
    )
    closed = 0
    for row in rows:
        stats = compute_scoped_session_stats(
            classroom_id,
            row['session_id'],
            row['start_time'],
            row['end_time'],
        )
        if session_should_be_active(
            'active',
            row['start_time'],
            stats['lastActivity'],
            idle_minutes=idle_minutes,
        ):
            continue

        end_time = stats['lastActivity'] or datetime.now()
        execute_update(
            """UPDATE ClassSessions
               SET end_time = ?, status = 'ended',
                   total_records = ?, avg_attention_score = ?,
                   high_attention_rate = ?, medium_attention_rate = ?, low_attention_rate = ?
               WHERE session_id = ? AND classroom_id = ?""",
            (
                end_time,
                stats['totalRecords'],
                stats['avgScore'],
                stats['highRate'],
                stats['mediumRate'],
                stats['lowRate'],
                row['session_id'],
                classroom_id,
            ),
        )
        closed += 1
    return closed


def effective_session_fields(
    db_row: dict,
    stats: Dict[str, Any],
    *,
    idle_minutes: int = STALE_SESSION_IDLE_MINUTES,
) -> Dict[str, Any]:
    """Map DB session + live monitoring stats to API payload fields."""
    from app.utils.datetime import format_datetime

    active = session_should_be_active(
        db_row.get('status') or '',
        db_row.get('start_time'),
        stats['lastActivity'],
        idle_minutes=idle_minutes,
    )
    status = 'active' if active else 'ended'
    end_time = db_row.get('end_time')
    if not active:
        end_time = end_time or stats['lastActivity'] or db_row.get('start_time')

    return {
        'status': status,
        'endTime': format_datetime(end_time) if end_time else None,
        'totalRecords': stats['totalRecords'],
        'avgScore': stats['avgScore'],
        'highRate': stats['highRate'],
        'mediumRate': stats['mediumRate'],
        'lowRate': stats['lowRate'],
    }
