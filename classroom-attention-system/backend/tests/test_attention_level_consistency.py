"""专注度分数与 high/medium/low 分档必须一致。"""
from app.config import Config
from app.services.attention_scoring import (
    attention_level_from_score,
    attention_thresholds,
    finalize_attention,
)


def test_attention_thresholds_match_config():
    t = attention_thresholds()
    assert t['high_min'] == float(Config.HIGH_ATTENTION_MIN)
    assert t['medium_min'] == float(Config.MEDIUM_ATTENTION_MIN)


def test_finalize_level_always_matches_score():
    medium_min = float(Config.MEDIUM_ATTENTION_MIN)
    high_min = float(Config.HIGH_ATTENTION_MIN)
    mid_score = (medium_min + high_min) / 2.0
    level = attention_level_from_score(mid_score)
    assert level == 'medium'
    score, level = finalize_attention(mid_score)
    assert score == round(mid_score, 2)
    assert level == 'medium'


def test_score_boundaries():
    high_min = float(Config.HIGH_ATTENTION_MIN)
    medium_min = float(Config.MEDIUM_ATTENTION_MIN)
    assert attention_level_from_score(high_min) == 'high'
    assert attention_level_from_score(high_min - 0.01) == 'medium'
    assert attention_level_from_score(medium_min) == 'medium'
    assert attention_level_from_score(medium_min - 0.01) == 'low'


def test_finalize_clamps_score():
    score, level = finalize_attention(11.0)
    assert score == 10.0
    assert level == 'high'
