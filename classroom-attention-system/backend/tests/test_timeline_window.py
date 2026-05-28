"""Tests for 3-second timeline window aggregation."""
from datetime import datetime

from app.utils.timeline_window import (
    aggregate_timeline_windows,
    fusion_window_sec,
    state_distribution_from_buckets,
)


def test_fusion_window_default_is_three_seconds():
    assert fusion_window_sec() == 3.0


def test_aggregate_timeline_windows_uses_sliding_three_second_window():
    base = datetime(2026, 5, 26, 10, 0, 0)
    rows = [
        {
            'student_id': 1,
            'real_name': '张三',
            'state_type': 'looking_forward',
            'attention_score': 8.0,
            'confidence': 0.9,
            'start_time': base,
        },
        {
            'student_id': 1,
            'real_name': '张三',
            'state_type': 'head_down',
            'attention_score': 4.0,
            'confidence': 0.8,
            'start_time': base.replace(second=1),
        },
        {
            'student_id': 2,
            'real_name': '李四',
            'state_type': 'looking_left',
            'attention_score': 6.0,
            'confidence': 0.7,
            'start_time': base.replace(second=2),
        },
    ]
    out = aggregate_timeline_windows(rows, window_sec=3.0)
    # 窗 (base, base+3s]：张三 2 条、李四 1 条
    assert len(out) == 2
    zhang = next(r for r in out if r['real_name'] == '张三')
    assert zhang['state_type'] == 'looking_forward'
    assert zhang['attention_score'] == 6.0
    assert zhang['start_time'] == base
    assert zhang['end_time'] == base.replace(second=3)
    assert zhang['duration_seconds'] == 3

    li = next(r for r in out if r['real_name'] == '李四')
    assert li['state_type'] == 'looking_left'

    dist = state_distribution_from_buckets(out)
    assert sum(item['count'] for item in dist) == 2


def test_aggregate_returns_empty_for_no_valid_timestamps():
    assert aggregate_timeline_windows([{'start_time': None}]) == []
