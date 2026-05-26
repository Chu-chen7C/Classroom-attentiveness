"""Build explicit score breakdown for monitoring API responses."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.config import Config


def _cfg_float(name: str, default: float) -> float:
    return float(getattr(Config, name, default))


def build_score_breakdown(
    *,
    base_score: float,
    final_score: float,
    attention_level: str,
    primary_reason: str,
    writing_confirmed: bool = False,
    hand_raised: bool = False,
    long_head_down: bool = False,
    long_eye_closed: bool = False,
    chat_side_confirmed: bool = False,
    phone_use_confirmed: bool = False,
    stillness_confirmed: bool = False,
    eye_status: str = 'open',
    head_orientation: str = '',
    behavior_cls: Optional[str] = None,
    attention_source: str = 'heuristic',
    timer_info: Optional[Dict[str, Any]] = None,
    writing_info: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    items: List[Dict[str, Any]] = []
    timer_info = timer_info or {}
    writing_info = writing_info or {}

    items.append({
        'key': 'base',
        'label': '基础分',
        'value': round(base_score, 2),
        'detail': f'融合前/启发式基准 {round(base_score, 2)}',
    })

    if writing_confirmed:
        items.append({
            'key': 'writing',
            'label': '写字学习',
            'value': +_cfg_float('ATTENTION_ALPHA_HEAD_DOWN_WRITING', 1.8),
            'detail': (
                f"检测到笔 + 头前倾/腕部桌面区 "
                f"(微动{writing_info.get('micro_motion_score', 0):.2f}, "
                f"持续{writing_info.get('writing_streak_sec', 0):.1f}s)"
            ),
        })
    elif long_head_down:
        items.append({
            'key': 'long_head_down',
            'label': '长时间低头',
            'value': -0.8,
            'detail': f"持续 {timer_info.get('head_down_duration_sec', 0):.1f}s",
        })

    if hand_raised:
        items.append({
            'key': 'hand_raise',
            'label': '举手参与',
            'value': +_cfg_float('ATTENTION_BOOST_HAND_RAISE', 0.5),
            'detail': '腕高于肩且连续确认',
        })

    if chat_side_confirmed:
        items.append({
            'key': 'chat_side',
            'label': '侧视/聊天',
            'value': _cfg_float('ATTENTION_ALPHA_CHAT', -2.2),
            'detail': f"侧视持续 {timer_info.get('chat_side_duration_sec', 0):.1f}s",
        })

    if phone_use_confirmed:
        items.append({
            'key': 'phone_use',
            'label': '玩手机',
            'value': -1.5,
            'detail': f"检测到手机持续 {timer_info.get('phone_use_duration_sec', 0):.1f}s",
        })

    if long_eye_closed or eye_status == 'both_closed':
        cap = _cfg_float('ATTENTION_EYE_CLOSED_CAP', 3.5)
        items.append({
            'key': 'eye_closed',
            'label': '闭眼/瞌睡',
            'value': cap - final_score if final_score > cap else 0,
            'detail': (
                f"EAR/眼部 {eye_status}, "
                f"持续 {timer_info.get('eye_closed_duration_sec', 0):.1f}s"
            ),
        })

    if stillness_confirmed and not writing_confirmed:
        items.append({
            'key': 'stillness',
            'label': '发呆',
            'value': -0.5,
            'detail': f"头部静止 {timer_info.get('stillness_duration_sec', 0):.1f}s",
        })

    if behavior_cls:
        items.append({
            'key': 'classifier',
            'label': '行为分类',
            'value': behavior_cls,
            'detail': f'来源 {attention_source}',
        })

    return {
        'primary_reason': primary_reason,
        'attention_level': attention_level,
        'final_score': round(float(final_score), 2),
        'items': items,
        'head_orientation': head_orientation,
    }


def resolve_primary_reason(
    *,
    writing_confirmed: bool,
    hand_raised: bool,
    long_head_down: bool,
    long_eye_closed: bool,
    chat_side_confirmed: bool,
    phone_use_confirmed: bool = False,
    stillness_confirmed: bool,
    head_orientation: str,
    behavior_cls: Optional[str],
) -> str:
    if writing_confirmed:
        return '写字/记笔记'
    if hand_raised:
        return '举手参与'
    if long_eye_closed:
        return '闭眼/瞌睡'
    if phone_use_confirmed or behavior_cls == '玩手机':
        return '玩手机'
    if chat_side_confirmed or behavior_cls == '左右聊天':
        return '侧视/聊天'
    if stillness_confirmed:
        return '发呆'
    if long_head_down:
        return '长时间低头'
    if behavior_cls:
        return behavior_cls
    if head_orientation:
        return head_orientation
    return '认真听课'
