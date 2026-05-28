"""Tests for history review per-session state distribution serialization."""
from app.routes.attention import _serialize_state_distribution


def test_serialize_state_distribution_maps_fields():
    rows = [
        {'state_type': 'head_down', 'count': 12, 'avg_score': 4.5},
        {'state_type': None, 'count': 3, 'avg_score': None},
    ]
    out = _serialize_state_distribution(rows)
    assert out == [
        {'stateType': 'head_down', 'count': 12, 'avgScore': 4.5},
        {'stateType': 'looking_forward', 'count': 3, 'avgScore': 0.0},
    ]
