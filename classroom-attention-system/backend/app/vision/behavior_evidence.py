"""
课堂行为证据融合：骨架优先、写字/玩手机需检测到笔/手机。

供 face_service / writing_state / harmonize 调用，避免启发式与分类器单独误判。
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from app.config import Config
from app.vision.head_orientation import (
    adjust_pitch_for_camera,
    infer_head_down_from_face_geometry,
    is_head_down_evidence,
    resolve_side_state_from_yaw,
)


def _cfg_bool(name: str, default: bool) -> bool:
    return bool(getattr(Config, name, default))


def _cfg_float(name: str, default: float) -> float:
    return float(getattr(Config, name, default))


def pose_is_reliable(pose_flags: Optional[Dict[str, Any]]) -> bool:
    return bool((pose_flags or {}).get('poseReliable'))


def behavior_detect_meta(pose_flags: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    return dict((pose_flags or {}).get('behaviorDetect') or {})


def apply_pose_first_head_down_gate(
    geo_head_down: bool,
    *,
    pitch_deg: Optional[float],
    pose_flags: Optional[Dict[str, Any]],
) -> bool:
    """骨架可靠时，禁止仅凭脸框几何单独判低头。"""
    if not geo_head_down:
        return False
    if not _cfg_bool('BEHAVIOR_POSE_FIRST_HEAD_DOWN', True):
        return True
    if not pose_is_reliable(pose_flags):
        return True

    flags = pose_flags or {}
    pitch_adj = adjust_pitch_for_camera(pitch_deg)
    pitch_soft = _cfg_float('HEAD_PITCH_DOWN_SOFT_DEG', 7.0)
    if flags.get('headUpPose') and not flags.get('headDownPose'):
        return False
    if pitch_adj is not None and pitch_adj < pitch_soft and not flags.get('headDownPose'):
        return False
    return True


def head_down_timer_evidence(
    *,
    pitch_deg: Optional[float] = None,
    pose_flags: Optional[Dict[str, Any]] = None,
    aspect_ratio: Optional[float] = None,
    face_rel_y_in_person: Optional[float] = None,
    eyes_not_detectable: bool = False,
    eyes_obscured: bool = False,
    face_bbox: Optional[Tuple[int, int, int, int]] = None,
    image_shape: Optional[Tuple[int, int]] = None,
    geo_head_down: bool = False,
) -> bool:
    """低头计时/融合用证据（不含 state 回声）。"""
    geo = bool(geo_head_down)
    if geo:
        geo = apply_pose_first_head_down_gate(
            geo,
            pitch_deg=pitch_deg,
            pose_flags=pose_flags,
        )
    if geo:
        return True
    return is_head_down_evidence(
        pitch_deg=pitch_deg,
        pose_flags=pose_flags,
        aspect_ratio=aspect_ratio,
        face_rel_y_in_person=face_rel_y_in_person,
        eyes_not_detectable=eyes_not_detectable,
        eyes_obscured=eyes_obscured,
        face_bbox=face_bbox,
        image_shape=image_shape,
    )


def chat_side_frame_evidence(
    *,
    behavior_cls: Optional[str] = None,
    state_type: str = 'looking_forward',
    yaw_deg: Optional[float] = None,
    pose_flags: Optional[Dict[str, Any]] = None,
    det_flags: Optional[Dict[str, Any]] = None,
) -> bool:
    """
    侧视/聊天帧证据：骨架可靠时需偏航角或转头关键点或检测器 turn_head；
    分类器「左右聊天」 alone 不足以触发（pose 不可靠时仍可参考分类器）。
    """
    det = det_flags or {}
    flags = pose_flags or {}
    yaw_thr = _cfg_float('HEAD_YAW_SIDE_DEG', 18.0)
    yaw_soft = yaw_thr * 0.72

    det_chat = bool(det.get('chatDetect') or det.get('turnHeadDetect'))
    yaw_ok = yaw_deg is not None and abs(float(yaw_deg)) >= yaw_soft
    side_state = state_type in ('looking_left', 'looking_right')
    pose_turn = bool(flags.get('turningHeadPose')) and pose_is_reliable(flags)

    if _cfg_bool('BEHAVIOR_CHAT_REQUIRE_POSE_YAW', True) and pose_is_reliable(flags):
        return bool(yaw_ok or pose_turn or det_chat or side_state)

    if det_chat or side_state or yaw_ok or pose_turn:
        return True
    if behavior_cls == '左右聊天':
        return True
    return False


def hand_raise_frame_evidence(
    *,
    pose_flags: Optional[Dict[str, Any]],
    upper_motion_raised: bool = False,
    det_hand_score: float = 0.0,
) -> bool:
    """举手：骨架可靠时以腕高于肩为主，检测器 raise_hand 可增强。"""
    flags = pose_flags or {}
    pose_hr = bool(flags.get('handRaised'))
    det_hr = bool(flags.get('handRaiseDetect')) or float(det_hand_score) >= 0.65

    if pose_is_reliable(flags):
        if _cfg_bool('BEHAVIOR_HAND_RAISE_REQUIRE_POSE', True):
            return pose_hr or (det_hr and pose_hr)
        return pose_hr or det_hr

    return pose_hr or det_hr or upper_motion_raised


def pen_near_for_writing(pose_flags: Optional[Dict[str, Any]]) -> bool:
    return bool(behavior_detect_meta(pose_flags).get('penNear'))


def phone_near_person(pose_flags: Optional[Dict[str, Any]]) -> bool:
    return bool(behavior_detect_meta(pose_flags).get('phoneDetect'))


def classifier_blend_weight(
    base_blend: float,
    *,
    pose_flags: Optional[Dict[str, Any]],
    geo_head_down: bool = False,
    head_down_state: bool = False,
) -> float:
    """骨架可靠时降低分类器权重，减少与 pitch/关键点冲突。"""
    blend = max(0.0, min(1.0, float(base_blend)))
    if pose_is_reliable(pose_flags):
        cap = _cfg_float('ATTENTION_CLS_BLEND_WEIGHT_POSE_RELIABLE', 0.38)
        blend = min(blend, cap)
    if (geo_head_down or head_down_state) and pose_is_reliable(pose_flags):
        blend = min(
            blend,
            _cfg_float('ATTENTION_CLS_BLEND_WEIGHT_HEAD_DOWN', 0.15),
        )
    return blend


def resolve_chat_state_from_evidence(
    *,
    yaw_deg: Optional[float],
    chat_evidence: bool,
    current_state: str,
) -> str:
    if not chat_evidence:
        return current_state
    side = resolve_side_state_from_yaw(yaw_deg)
    if side:
        return side
    if current_state in ('looking_left', 'looking_right'):
        return current_state
    return 'looking_right'
