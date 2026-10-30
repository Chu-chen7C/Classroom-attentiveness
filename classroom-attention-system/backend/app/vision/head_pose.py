"""头部朝向判定：骨架 pitch、躯干姿势与脸框几何（不使用眼部状态）。"""
from typing import Any, Dict, Optional

import cv2
import numpy as np

from app.config import Config
from app.vision.head_orientation import (
    adjust_pitch_for_camera,
    classify_head_orientation,
    is_trunk_head_down_pose,
)


def _cfg_float(name: str, default: float) -> float:
    return float(getattr(Config, name, default))


def analyze_attention_state(
    face_region: np.ndarray,
    full_image: Optional[np.ndarray] = None,
    face_box: Optional[Dict[str, Any]] = None,
    *,
    pitch_deg: Optional[float] = None,
    yaw_deg: Optional[float] = None,
    pose_flags: Optional[Dict[str, Any]] = None,
    face_rel_y_in_person: Optional[float] = None,
) -> dict:
    """
    仅根据头部姿态判定抬头/低头/正视/侧视。

    眼部开闭不参与任何判定：教室远景摄像头无法稳定识别眼睛状态，
    把「看不清眼睛」当作闭眼或低头会引入大量误判，因此完全舍弃眼部特征。
    `full_image` 与 `face_box` 保留仅为兼容既有调用签名。
    """
    if len(face_region.shape) == 3:
        gray = cv2.cvtColor(face_region, cv2.COLOR_BGR2GRAY)
    else:
        gray = face_region.copy()

    h, w = gray.shape[:2]
    aspect_ratio = w / float(h) if h > 0 else 1.0

    flags = dict(pose_flags or {})
    score_head_down = _cfg_float('HEAD_POSE_SCORE_HEAD_DOWN', 6.2)

    trunk_down = is_trunk_head_down_pose(
        flags,
        pitch_deg=pitch_deg,
        face_rel_y_in_person=face_rel_y_in_person,
    )

    if trunk_down:
        state_type = 'head_down'
        attention_score = score_head_down
        details: Dict[str, Any] = {'reason': '躯干俯身/骨架低头'}
    else:
        state_type, attention_score, reason = classify_head_orientation(
            aspect_ratio=aspect_ratio,
            pitch_deg=pitch_deg,
            yaw_deg=yaw_deg,
            pose_flags=flags,
            face_rel_y_in_person=face_rel_y_in_person,
        )
        details = {
            'reason': reason,
            'pitchDeg': pitch_deg,
            'yawDeg': yaw_deg,
            'faceRelYInPerson': face_rel_y_in_person,
        }

    return {
        'state': state_type,
        'attentionScore': round(float(attention_score), 2),
        'details': details,
        'aspectRatio': round(float(aspect_ratio), 3),
    }


__all__ = ['analyze_attention_state', 'adjust_pitch_for_camera']
