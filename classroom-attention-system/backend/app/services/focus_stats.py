"""
Daily focus statistics rollup for SQL Server (FocusStatDaily), sourced from BehaviorDetail.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Union

from app.database import execute_query, transaction
from app.services.attention_scoring import sql_count_high, sql_count_low, sql_count_medium

logger = logging.getLogger(__name__)


def _parse_date(d: Union[str, date, datetime]) -> date:
    if isinstance(d, date) and not isinstance(d, datetime):
        return d
    if isinstance(d, datetime):
        return d.date()
    s = str(d)[:10]
    return datetime.strptime(s, '%Y-%m-%d').date()


def _utc_offset() -> timedelta:
    return datetime.now() - datetime.utcnow()


def rollup_focus_stat_daily(classroom_id: int, stat_date: Union[str, date, datetime]) -> Dict[str, Any]:
    """
    MERGE aggregates from BehaviorDetail into FocusStatDaily for one classroom + local calendar day.

    BehaviorDetail.recorded_at 存的是 UTC，这里把「本地自然日」换算成 UTC 区间再聚合，
    避免 00:00–07:59 的课堂被算到前一天。
    """
    d = _parse_date(stat_date)
    d_sql = d.isoformat()

    offset = _utc_offset()
    start_utc = datetime.combine(d, time.min) - offset
    end_utc = start_utc + timedelta(days=1)

    merge_sql = f"""
MERGE dbo.FocusStatDaily AS tgt
USING (
  SELECT classroom_id, student_id, CAST(? AS DATE) AS stat_date,
    COUNT(*) AS behavior_samples,
    CAST(AVG(CAST(attention_score AS DECIMAL(9,4))) AS DECIMAL(5,2)) AS avg_attention_score,
    {sql_count_high('attention_score')} AS high_count,
    {sql_count_medium('attention_score')} AS medium_count,
    {sql_count_low('attention_score')} AS low_count,
    SUM(CASE WHEN state_type IN (N'head_down', N'eyes_closed_both', N'eyes_closed_single')
        THEN 1 ELSE 0 END) AS anomaly_count
  FROM dbo.BehaviorDetail
  WHERE classroom_id = ? AND student_id IS NOT NULL
    AND recorded_at >= ? AND recorded_at < ?
  GROUP BY classroom_id, student_id
) AS src
ON tgt.classroom_id = src.classroom_id AND tgt.student_id = src.student_id AND tgt.stat_date = src.stat_date
WHEN MATCHED THEN
  UPDATE SET
    behavior_samples = src.behavior_samples,
    attention_samples = src.behavior_samples,
    avg_attention_score = src.avg_attention_score,
    high_count = src.high_count,
    medium_count = src.medium_count,
    low_count = src.low_count,
    anomaly_count = src.anomaly_count,
    focus_rate = CASE WHEN src.behavior_samples > 0
      THEN CAST((src.high_count + src.medium_count) * 100.0 AS DECIMAL(9,4)) / CAST(src.behavior_samples AS DECIMAL(9,4))
      ELSE 0 END,
    updated_at = SYSUTCDATETIME()
WHEN NOT MATCHED BY TARGET THEN
  INSERT (classroom_id, student_id, stat_date, behavior_samples, attention_samples, avg_attention_score,
    high_count, medium_count, low_count, anomaly_count, focus_rate)
  VALUES (src.classroom_id, src.student_id, src.stat_date, src.behavior_samples, src.behavior_samples,
    src.avg_attention_score, src.high_count, src.medium_count, src.low_count, src.anomaly_count,
    CASE WHEN src.behavior_samples > 0
      THEN CAST((src.high_count + src.medium_count) * 100.0 AS DECIMAL(9,4)) / CAST(src.behavior_samples AS DECIMAL(9,4))
      ELSE 0 END);
"""
    with transaction() as cur:
        try:
            cur.execute(merge_sql, (d_sql, int(classroom_id), start_utc, end_utc))
        except Exception:
            logger.exception('[focus_stats] MERGE failed')
            raise

    cnt = execute_query(
        """SELECT COUNT(*) AS c FROM dbo.FocusStatDaily
           WHERE classroom_id = ? AND stat_date = ?""",
        (int(classroom_id), d_sql),
    )
    rows = int(cnt[0]['c']) if cnt else 0
    return {'classroomId': int(classroom_id), 'statDate': d_sql, 'rowCount': rows}


def query_focus_stat_daily(classroom_id: int, days: int = 14) -> List[Dict[str, Any]]:
    days = max(1, min(int(days), 366))
    return execute_query(
        """SELECT TOP 500
               f.id, f.student_id, s.real_name, s.student_number,
               f.stat_date, f.behavior_samples, f.avg_attention_score,
               f.high_count, f.medium_count, f.low_count,
               f.focus_rate, f.anomaly_count, f.updated_at
            FROM dbo.FocusStatDaily f
            INNER JOIN dbo.Students s ON s.id = f.student_id
            WHERE f.classroom_id = ?
              AND f.stat_date >= DATEADD(day, -?, CAST(GETDATE() AS DATE))
            ORDER BY f.stat_date DESC, f.avg_attention_score DESC""",
        (int(classroom_id), days),
    )
