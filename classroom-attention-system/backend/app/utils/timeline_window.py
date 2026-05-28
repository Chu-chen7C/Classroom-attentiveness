"""
将监控采样聚合为 3 秒滑动窗（与 ATTENTION_CLS_FUSION_WINDOW_SEC / 摄像头窗内融合一致）。

每个输出点对应窗 (t-window, t] 内的样本：右端点 t 按窗宽步进，与实时 deque 剪枝逻辑一致。
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app.config import Config
from app.services.attention_scoring import attention_level_from_score
from app.utils.datetime import parse_datetime


def fusion_window_sec() -> float:
    return float(getattr(Config, 'ATTENTION_CLS_FUSION_WINDOW_SEC', 3.0))


def _coerce_datetime(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return parse_datetime(value)
        except (TypeError, ValueError):
            return None
    return None


def _dominant_state(samples: List[Tuple[str, float]]) -> str:
    if not samples:
        return 'looking_forward'
    weights: Dict[str, float] = defaultdict(float)
    for state, weight in samples:
        key = state or 'looking_forward'
        weights[key] += max(0.05, float(weight))
    return max(weights.items(), key=lambda item: item[1])[0]


def aggregate_timeline_windows(
    rows: List[dict],
    *,
    window_sec: Optional[float] = None,
    time_key: str = 'start_time',
) -> List[dict]:
    """
    按学生聚合 3 秒滑动窗：窗 (end-window, end]，end 从首样本对齐后每 window 秒推进。
    """
    win = window_sec if window_sec is not None else fusion_window_sec()
    if win <= 0 or not rows:
        return []

    parsed: List[dict] = []
    for row in rows:
        ts = _coerce_datetime(row.get(time_key))
        if ts is None:
            continue
        parsed.append({**row, '_ts': ts})

    if not parsed:
        return []

    win_delta = timedelta(seconds=win)
    anchor = min(item['_ts'] for item in parsed)
    max_ts = max(item['_ts'] for item in parsed)

    by_student: Dict[Any, List[dict]] = defaultdict(list)
    for row in parsed:
        student_key = row.get('student_id')
        if student_key is None:
            student_key = row.get('real_name') or 'unknown'
        by_student[student_key].append(row)

    aggregated: List[dict] = []
    t_end = anchor + win_delta
    last_end = max_ts + win_delta

    while t_end <= last_end:
        t_start = t_end - win_delta
        for _student_key, student_rows in by_student.items():
            window_rows = [r for r in student_rows if t_start <= r['_ts'] <= t_end]
            if not window_rows:
                continue

            states: List[Tuple[str, float]] = []
            scores: List[float] = []
            real_name = None
            student_id = None
            for row in window_rows:
                real_name = row.get('real_name') or real_name
                student_id = row.get('student_id') if row.get('student_id') is not None else student_id
                try:
                    weight = float(row.get('confidence') if row.get('confidence') is not None else 0.85)
                except (TypeError, ValueError):
                    weight = 0.85
                states.append((row.get('state_type') or 'looking_forward', weight))
                try:
                    scores.append(float(row.get('attention_score') or 0))
                except (TypeError, ValueError):
                    scores.append(0.0)

            avg_score = sum(scores) / len(scores) if scores else 0.0
            window_score = round(avg_score, 2)
            aggregated.append({
                'state_type': _dominant_state(states),
                'attention_score': window_score,
                'attention_level': attention_level_from_score(window_score),
                'start_time': t_start,
                'end_time': t_end,
                'duration_seconds': int(win),
                'state_details': None,
                'real_name': real_name,
                'student_id': student_id,
            })
        t_end += win_delta

    aggregated.sort(key=lambda item: (item['start_time'], item.get('real_name') or ''))
    return aggregated


def state_distribution_from_buckets(
    buckets: List[dict],
) -> List[dict]:
    """由 3 秒窗时间线统计状态分布（每窗计 1 次）。"""
    counts: Dict[str, int] = defaultdict(int)
    score_sums: Dict[str, float] = defaultdict(float)
    for row in buckets:
        state = row.get('state_type') or 'looking_forward'
        counts[state] += 1
        try:
            score_sums[state] += float(row.get('attention_score') or 0)
        except (TypeError, ValueError):
            pass
    rows = sorted(counts.items(), key=lambda item: item[1], reverse=True)
    return [
        {
            'state_type': state,
            'count': count,
            'avg_score': round(score_sums[state] / count, 2) if count else 0.0,
        }
        for state, count in rows
    ]
