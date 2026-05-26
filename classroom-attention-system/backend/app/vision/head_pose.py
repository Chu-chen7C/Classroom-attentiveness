"""Head pose + eye open/closed; head orientation via pitch / pose keypoints."""
from typing import Any, Dict, Optional

import cv2
import numpy as np

from app.config import Config
from app.vision.head_orientation import (
    classify_head_orientation,
    is_trunk_head_down_pose,
    eyes_obscured_for_head_down,
    adjust_pitch_for_camera,
)
from app.vision.eye_analysis import analyze_eyes


def _cfg_float(name: str, default: float) -> float:
    return float(getattr(Config, name, default))


def analyze_attention_state(
    face_region: np.ndarray,
    full_image: Optional[np.ndarray] = None,
    face_box: Optional[Dict[str, Any]] = None,
    cascade_eye=None,
    *,
    pitch_deg: Optional[float] = None,
    yaw_deg: Optional[float] = None,
    pose_flags: Optional[Dict[str, Any]] = None,
    face_rel_y_in_person: Optional[float] = None,
) -> dict:
    """
    眼部开闭 + 头部朝向（抬头/低头/正视/侧视）。
    低头：躯干俯身 + 眼部难检测，或骨架/俯仰角单独达标。
    """
    if len(face_region.shape) == 3:
        gray = cv2.cvtColor(face_region, cv2.COLOR_BGR2GRAY)
    else:
        gray = face_region.copy()

    h, w = gray.shape[:2]
    aspect_ratio = w / float(h) if h > 0 else 1.0

    eye_info = analyze_eyes(face_region, cascade_eye=cascade_eye)
    eye_status = eye_info.get('eye_status', 'open')
    eyes_not_detectable = bool(eye_info.get('eyes_not_detectable'))
    eyes_obscured = eyes_obscured_for_head_down(eye_info)
    blur_val = eye_info.get('blur_value', 0.0)
    eye_count = int(eye_info.get('eye_count', 0))

    flags = dict(pose_flags or {})
    flags['eyesNotDetectable'] = eyes_not_detectable
    flags['eyesObscured'] = eyes_obscured

    score_eye_closed = _cfg_float('HEAD_POSE_SCORE_EYE_CLOSED', 3.5)
    score_eye_partial = _cfg_float('HEAD_POSE_SCORE_EYE_PARTIAL', 4.8)
    score_head_down = _cfg_float('HEAD_POSE_SCORE_HEAD_DOWN', 6.2)
    score_forward = _cfg_float('HEAD_POSE_SCORE_FORWARD', 9.0)

    pitch_adj = adjust_pitch_for_camera(pitch_deg)
    pitch_soft = _cfg_float('HEAD_PITCH_DOWN_SOFT_DEG', 7.0)
    rel_soft = _cfg_float('HEAD_DOWN_FACE_REL_Y_SOFT', 0.54)

    state_type = 'looking_forward'
    attention_score = score_forward
    details: Dict[str, Any] = {
        'earAvg': eye_info.get('ear_avg'),
        'earSource': eye_info.get('source'),
        'leftEar': eye_info.get('left_ear'),
        'rightEar': eye_info.get('right_ear'),
        'eyesNotDetectable': eyes_not_detectable,
        'eyesObscured': eyes_obscured,
    }

    trunk_down = is_trunk_head_down_pose(
        flags,
        pitch_deg=pitch_deg,
        face_rel_y_in_person=face_rel_y_in_person,
    )

    if trunk_down:
        state_type = 'head_down'
        attention_score = score_head_down
        details['reason'] = '躯干俯身/骨架低头'
    elif eyes_obscured and pitch_adj is not None and pitch_adj >= pitch_soft - 1.0:
        state_type = 'head_down'
        attention_score = score_head_down
        details['reason'] = '俯仰角+眼部难检测'
    elif eye_status == 'both_closed' and trunk_down:
        state_type = 'head_down'
        attention_score = score_head_down
        details['reason'] = '躯干低头(双眼不可见/闭合)'
    elif eye_status == 'both_closed':
        state_type = 'eyes_closed_both'
        attention_score = score_eye_closed
        details['reason'] = '双眼闭合(EAR/Haar)'
    elif eye_status == 'single_closed' and (trunk_down or eyes_obscured):
        state_type = 'head_down'
        attention_score = score_head_down
        details['reason'] = '躯干低头且眼部难检测'
    elif eye_status == 'single_closed':
        state_type = 'eyes_closed_single'
        attention_score = score_eye_partial
        details['reason'] = '单眼闭合(EAR/Haar)'
    elif eye_status == 'not_detected' and (
        trunk_down
        or (pitch_adj is not None and pitch_adj >= pitch_soft)
        or (face_rel_y_in_person is not None and face_rel_y_in_person >= rel_soft)
    ):
        state_type = 'head_down'
        attention_score = score_head_down
        details['reason'] = '未检测到眼部且俯身'
    else:
        eyes_open = eye_status == 'open'
        state_type, attention_score, reason = classify_head_orientation(
            aspect_ratio=aspect_ratio,
            pitch_deg=pitch_deg,
            yaw_deg=yaw_deg,
            pose_flags=flags,
            face_rel_y_in_person=face_rel_y_in_person,
            eyes_open=eyes_open,
            eyes_not_detectable=eyes_not_detectable,
            eyes_obscured=eyes_obscured,
        )
        details['reason'] = reason
        details['pitchDeg'] = pitch_deg
        details['yawDeg'] = yaw_deg
        details['faceRelYInPerson'] = face_rel_y_in_person

    return {
        'state': state_type,
        'attentionScore': round(float(attention_score), 2),
        'details': details,
        'blurValue': round(float(blur_val), 2),
        'aspectRatio': round(float(aspect_ratio), 3),
        'eyeCount': eye_count,
        'eyeStatus': eye_status,
        'eyesNotDetectable': eyes_not_detectable,
        'eyesObscured': eyes_obscured,
    }
