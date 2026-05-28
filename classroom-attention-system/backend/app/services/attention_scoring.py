"""
窗内 αᵢ 加权专注度（与论文式 18 同构）及统一分档。

A(t) = S₀ + Σᵢ αᵢ · fᵢ(t)，fᵢ 为窗内置信度加权行为占比。
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Deque, Dict, Optional, Tuple

from app.config import Config

# 四分类标签（与 attention_classifier_service 一致）
BEHAVIOR_LABELS = (
    '低头不看黑板',
    '认真听课',
    '左右聊天',
    '其他行为',
)


def _float_env(name: str, default: float) -> float:
    return float(getattr(Config, name, default))


def get_behavior_alphas(
    *,
    writing_active: bool = False,
) -> Dict[str, float]:
    """各类别 αᵢ；低头在写字场景下切换为正向权重。"""
    head_alpha = (
        _float_env('ATTENTION_ALPHA_HEAD_DOWN_WRITING', 1.8)
        if writing_active
        else _float_env('ATTENTION_ALPHA_HEAD_DOWN', -0.3)
    )
    return {
        '认真听课': _float_env('ATTENTION_ALPHA_ATTENTIVE', 2.8),
        '低头不看黑板': head_alpha,
        '左右聊天': _float_env('ATTENTION_ALPHA_CHAT', -2.2),
        '其他行为': _float_env('ATTENTION_ALPHA_OTHER', 0.0),
    }


def compute_window_attention_score(
    samples: Deque[Tuple[float, str, float]],
    *,
    writing_active: bool = False,
    sleeping_on_desk: bool = False,
    hand_raised: bool = False,
) -> Tuple[str, float, float]:
    """
    由窗内样本计算专注度。

    samples: deque[(ts, label, conf)]
    返回: (主导行为标签, 专注度 0–10, 平均置信度)
    """
    if not samples:
        return '其他行为', _float_env('ATTENTION_FUSION_BASE_SCORE', 6.8), 0.0

    label_weights: Counter = Counter()
    conf_sum = 0.0
    n = 0
    for _, label, conf in samples:
        w = max(0.05, float(conf))
        label_weights[str(label)] += w
        conf_sum += float(conf)
        n += 1

    total_w = sum(label_weights.values())
    if total_w <= 0:
        base = _float_env('ATTENTION_FUSION_BASE_SCORE', 6.8)
        return '其他行为', round(base, 2), 0.0

    alphas = get_behavior_alphas(writing_active=writing_active)
    base = _float_env('ATTENTION_FUSION_BASE_SCORE', 6.8)
    score = base
    for label, w in label_weights.items():
        freq = w / total_w
        alpha = alphas.get(label, 0.0)
        score += alpha * freq

    if hand_raised:
        score += _float_env('ATTENTION_BOOST_HAND_RAISE', 0.5)
    if sleeping_on_desk:
        score = min(score, _float_env('ATTENTION_CAP_SLEEPING', 2.0))

    stable_label = label_weights.most_common(1)[0][0]
    avg_conf = conf_sum / max(1, n)
    score = round(max(0.0, min(10.0, score)), 2)
    return stable_label, score, round(avg_conf, 4)


# API/库字段兼容：expression_type 仅表示眼部状态（不再使用笑脸/皱眉等模糊表情）
EYE_STATUS_TO_EXPRESSION = {
    'open': 'eyes_open',
    'both_closed': 'eyes_closed',
    'single_closed': 'eyes_partial',
}


def expression_type_from_eye_status(eye_status: Optional[str]) -> str:
    key = (eye_status or 'open').lower()
    return EYE_STATUS_TO_EXPRESSION.get(key, 'eyes_open')


def apply_eye_status_adjustment(score: float, eye_status: Optional[str]) -> float:
    """闭眼压低分数；睁眼略放宽（仅眼部，无表情模块）。"""
    s = float(score)
    status = (eye_status or 'open').lower()
    if status == 'both_closed':
        cap = _float_env('ATTENTION_EYE_CLOSED_CAP', 3.5)
        s = min(s, cap)
    elif status == 'single_closed':
        cap = _float_env('ATTENTION_EYE_PARTIAL_CAP', 4.8)
        s = min(s, cap)
    else:
        boost = _float_env('ATTENTION_EYE_OPEN_BOOST', 0.35)
        s = min(10.0, s + boost)
    return round(max(0.0, min(10.0, s)), 2)


def attention_thresholds() -> Dict[str, float]:
    """全系统统一阈值（监控分档、SQL 统计、API）。"""
    return {
        'high_min': float(getattr(Config, 'HIGH_ATTENTION_MIN', 6.5)),
        'medium_min': float(getattr(Config, 'MEDIUM_ATTENTION_MIN', 3.5)),
    }


def attention_level_from_score(score: float) -> str:
    """高/中/低分档，阈值来自 Config。"""
    t = attention_thresholds()
    high_min, medium_min = t['high_min'], t['medium_min']
    if score >= high_min:
        return 'high'
    if score >= medium_min:
        return 'medium'
    return 'low'


def finalize_attention(score: float) -> Tuple[float, str]:
    """对外展示分数与等级必须成对一致。"""
    s = round(max(0.0, min(10.0, float(score))), 2)
    return s, attention_level_from_score(s)


def sql_count_high(score_column: str) -> str:
    h = attention_thresholds()['high_min']
    return f"SUM(CASE WHEN {score_column} >= {h} THEN 1 ELSE 0 END)"


def sql_count_medium(score_column: str) -> str:
    t = attention_thresholds()
    h, m = t['high_min'], t['medium_min']
    return f"SUM(CASE WHEN {score_column} >= {m} AND {score_column} < {h} THEN 1 ELSE 0 END)"


def sql_count_low(score_column: str) -> str:
    m = attention_thresholds()['medium_min']
    return f"SUM(CASE WHEN {score_column} < {m} THEN 1 ELSE 0 END)"


def sql_rate_high(score_column: str) -> str:
    return f"{sql_count_high(score_column)} * 100.0 / NULLIF(COUNT(*), 0)"


def sql_rate_medium(score_column: str) -> str:
    return f"{sql_count_medium(score_column)} * 100.0 / NULLIF(COUNT(*), 0)"


def sql_rate_low(score_column: str) -> str:
    return f"{sql_count_low(score_column)} * 100.0 / NULLIF(COUNT(*), 0)"
