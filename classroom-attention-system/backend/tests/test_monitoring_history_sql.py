"""Tests for monitoring history SQL helpers and query builder (AD + BD source)."""
from app.utils.monitoring_history_sql import (
    session_scope_ad,
    session_scope_bd,
    session_scope_params,
    ATTENTION_EXPR_TO_STATE_SQL,
)
from app.utils.query_builder import TimelineQueryBuilder, SessionQueryBuilder


def test_session_scope_sql_contains_tables():
    assert 'ad.session_id' in session_scope_ad('ad')
    assert 'bd.recorded_at' in session_scope_bd('bd')


def test_session_scope_params_order():
    assert session_scope_params('sess1', '2026-01-01', '2026-01-02') == (
        'sess1', '2026-01-01', '2026-01-02',
    )


def test_timeline_query_uses_behavior_detail():
    sql, params = TimelineQueryBuilder.build_timeline_query(classroom_id=1, days=7)
    assert 'BehaviorDetail' in sql
    assert 'AttentionStateTimeline' not in sql
    assert params[0] == 1


def test_summary_query_uses_attention_data():
    sql, _ = TimelineQueryBuilder.build_summary_query(classroom_id=2, days=14)
    assert 'AttentionData' in sql
    assert 'AttentionStateTimeline' not in sql


def test_session_students_query_uses_attention_data():
    sql, params = SessionQueryBuilder.build_session_students_query(3, 'session_abc')
    assert 'AttentionData' in sql
    assert params == (3, 'session_abc')


def test_attention_expr_to_state_sql_maps_head_down():
    assert "WHEN N'head_down' THEN N'head_down'" in ATTENTION_EXPR_TO_STATE_SQL
    assert 'ad.expression_type' in ATTENTION_EXPR_TO_STATE_SQL
