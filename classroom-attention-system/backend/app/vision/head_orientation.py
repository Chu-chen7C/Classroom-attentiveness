"""
头部朝向判定：融合骨架 pitch、人体关键点与脸框几何。

POCO/课堂行为语义（傅圣深等）：
- 抬头 raise head：面向前方/教师/摄像头
- 低头 bow head：俯身看桌面，需多证据同时满足，避免俯视摄像头误判

俯视安装时 pitch 系统性偏大，使用 HEAD_PITCH_CAMERA_BIAS 校正。
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from app.config import Config


def _cfg_float(name: str, default: float) -> float:
    return float(getattr(Config, name, default))


def adjust_pitch_for_camera(pitch_deg: Optional[float]) -> Optional[float]:
    """俯视/高机位摄像头：减去安装俯角带来的 pitch 偏差。"""
    if pitch_deg is None:
        return None
    bias = _cfg_float('HEAD_PITCH_CAMERA_BIAS', 8.0)
    return round(float(pitch_deg) - bias, 3)


def eyes_obscured_for_head_down(eye_info: Dict[str, Any]) -> bool:
    """低头看桌面时：眼点难检、单眼/闭眼见多，与躯干姿势组合判低头。"""
    if bool(eye_info.get('eyes_not_detectable')):
        return True
    status = str(eye_info.get('eye_status') or '')
    if status in ('not_detected', 'single_closed', 'both_closed'):
        return True
    ear = eye_info.get('ear_avg')
    if ear is not None and float(ear) < float(getattr(Config, 'EYE_EAR_SINGLE_CLOSED_THRESHOLD', 0.21)):
        return True
    if int(eye_info.get('eye_count', -1)) <= 0 and eye_info.get('source') == 'haar':
        return True
    return False


def infer_head_down_from_face_geometry(
    *,
    aspect_ratio: Optional[float] = None,
    pitch_deg: Optional[float] = None,
    face_rel_y_in_person: Optional[float] = None,
    face_bbox: Optional[Tuple[int, int, int, int]] = None,
    image_shape: Optional[Tuple[int, int]] = None,
) -> bool:
    """
    无人体骨架时的低头推断：俯身看桌面时脸框常变宽、俯仰角偏大、人脸偏下。
    用于暗光/单人近景等 pose 不可用场景。
    """
    pitch_soft = _cfg_float('HEAD_PITCH_DOWN_SOFT_DEG', 7.0)
    pitch_down = _cfg_float('HEAD_PITCH_DOWN_DEG', 10.0)
    rel_soft = _cfg_float('HEAD_DOWN_FACE_REL_Y_SOFT', 0.54)
    aspect_min = _cfg_float('HEAD_DOWN_FACE_ASPECT_MIN', 0.94)
    box_aspect_min = _cfg_float('HEAD_DOWN_FACE_BOX_ASPECT_MIN', 1.02)

    pitch_adj = adjust_pitch_for_camera(pitch_deg)
    if pitch_adj is None and aspect_ratio is not None and aspect_ratio >= aspect_min:
        pitch_adj = 3.0 + max(0.0, aspect_ratio - aspect_min) * 18.0

    if pitch_adj is not None and pitch_adj >= pitch_soft - 2.5:
        return True
    if pitch_adj is not None and pitch_adj >= pitch_down - 4.0 and aspect_ratio is not None and aspect_ratio >= aspect_min:
        return True

    if face_rel_y_in_person is not None and face_rel_y_in_person >= rel_soft - 0.08:
        return True

    if aspect_ratio is not None and aspect_ratio >= box_aspect_min:
        return True

    if face_bbox and image_shape and len(image_shape) >= 2:
        ih = int(image_shape[0])
        if ih > 0:
            fx, fy, fw, fh = map(float, face_bbox)
            ar = fw / max(1.0, fh)
            cy_ratio = (fy + fh / 2.0) / ih
            if ar >= aspect_min and fh / ih >= 0.06:
                return True
            if ar >= box_aspect_min:
                return True
            if cy_ratio >= 0.32 and ar >= aspect_min - 0.04:
                return True
    return False


def is_trunk_head_down_pose(
    pose_flags: Optional[Dict[str, Any]] = None,
    *,
    pitch_deg: Optional[float] = None,
    face_rel_y_in_person: Optional[float] = None,
) -> bool:
    """躯干/骨架是否呈现低头俯身（不含眼部条件）。"""
    flags = pose_flags or {}
    if flags.get('headDownPose') or flags.get('headDownDetect') or flags.get('trunkBowPose'):
        return True

    pitch_adj = adjust_pitch_for_camera(pitch_deg)
    pitch_soft = _cfg_float('HEAD_PITCH_DOWN_SOFT_DEG', 7.0)
    pitch_down = _cfg_float('HEAD_PITCH_DOWN_DEG', 10.0)
    pose_ok = bool(flags.get('poseReliable'))
    rel_soft = _cfg_float('HEAD_DOWN_FACE_REL_Y_SOFT', 0.54)

    if pitch_adj is not None and pitch_adj >= pitch_down and pose_ok:
        return True
    if pitch_adj is not None and pitch_adj >= pitch_soft and pose_ok:
        return True
    if (
        pose_ok
        and face_rel_y_in_person is not None
        and face_rel_y_in_person >= rel_soft
    ):
        return True
    if pitch_adj is not None and pitch_adj >= pitch_soft and (
        flags.get('headDownPose') or flags.get('trunkBowPose')
    ):
        return True

    if (
        pose_ok
        and face_rel_y_in_person is not None
        and face_rel_y_in_person >= rel_soft
        and (flags.get('headDownPose') or flags.get('trunkBowPose'))
    ):
        return True
    return False


def is_head_down_evidence(
    *,
    pitch_deg: Optional[float] = None,
    pose_flags: Optional[Dict[str, Any]] = None,
    aspect_ratio: Optional[float] = None,
    face_rel_y_in_person: Optional[float] = None,
    eyes_not_detectable: bool = False,
    eyes_obscured: bool = False,
    face_bbox: Optional[Tuple[int, int, int, int]] = None,
    image_shape: Optional[Tuple[int, int]] = None,
) -> bool:
    """
    是否具备「明确低头」证据（用于计时、趴桌等）。
    优先：躯干低头 + 眼部检测不到（俯视看桌面时常见）。
    """
    if infer_head_down_from_face_geometry(
        aspect_ratio=aspect_ratio,
        pitch_deg=pitch_deg,
        face_rel_y_in_person=face_rel_y_in_person,
        face_bbox=face_bbox,
        image_shape=image_shape,
    ):
        return True

    flags = pose_flags or {}
    trunk_down = is_trunk_head_down_pose(
        pose_flags,
        pitch_deg=pitch_deg,
        face_rel_y_in_person=face_rel_y_in_person,
    )

    obscured = eyes_obscured or eyes_not_detectable

    if trunk_down and obscured:
        return True
    if trunk_down:
        return True

    pitch_adj = adjust_pitch_for_camera(pitch_deg)
    pitch_down = _cfg_float('HEAD_PITCH_DOWN_DEG', 10.0)
    pitch_soft = _cfg_float('HEAD_PITCH_DOWN_SOFT_DEG', 7.0)
    aspect_bow_min = _cfg_float('HEAD_POSE_HEAD_DOWN_ASPECT_MIN', 0.88)
    rel_y_bow_min = _cfg_float('HEAD_DOWN_FACE_REL_Y_IN_PERSON', 0.60)
    rel_soft = _cfg_float('HEAD_DOWN_FACE_REL_Y_SOFT', 0.54)
    pose_down = bool(flags.get('headDownPose') or flags.get('trunkBowPose'))
    pose_ok = bool(flags.get('poseReliable'))

    if pitch_adj is not None and pitch_adj >= pitch_down + 1.5:
        return True
    if pitch_adj is not None and pitch_adj >= pitch_down and pose_ok and pose_down:
        return True
    if pitch_adj is not None and pitch_adj >= pitch_soft and obscured:
        return True
    if pitch_adj is not None and pitch_adj >= pitch_soft and (
        pose_down or (face_rel_y_in_person is not None and face_rel_y_in_person >= rel_soft)
    ):
        return True
    if (
        pose_ok
        and pose_down
        and aspect_ratio is not None
        and aspect_ratio >= aspect_bow_min
        and face_rel_y_in_person is not None
        and face_rel_y_in_person >= rel_y_bow_min
    ):
        return True
    if (
        aspect_ratio is not None
        and aspect_ratio >= aspect_bow_min + 0.04
        and pitch_adj is not None
        and pitch_adj >= pitch_soft
        and face_rel_y_in_person is not None
        and face_rel_y_in_person >= rel_soft
    ):
        return True
    return False


def classify_head_orientation(
    *,
    aspect_ratio: float,
    pitch_deg: Optional[float] = None,
    yaw_deg: Optional[float] = None,
    pose_flags: Optional[Dict[str, Any]] = None,
    face_rel_y_in_person: Optional[float] = None,
    eyes_open: bool = True,
    eyes_not_detectable: bool = False,
    eyes_obscured: bool = False,
) -> Tuple[str, float, str]:
    """
    返回 (state_type, attention_score, reason)。
    """
    flags = pose_flags or {}
    pose_ok = bool(flags.get('poseReliable'))
    pose_down = bool(flags.get('headDownPose'))
    pose_up = bool(flags.get('headUpPose'))

    pitch_adj = adjust_pitch_for_camera(pitch_deg)
    pitch_down = _cfg_float('HEAD_PITCH_DOWN_DEG', 10.0)
    pitch_soft = _cfg_float('HEAD_PITCH_DOWN_SOFT_DEG', 7.0)
    pitch_up = _cfg_float('HEAD_PITCH_UP_DEG', -12.0)
    yaw_side = _cfg_float('HEAD_YAW_SIDE_DEG', 18.0)
    rel_soft = _cfg_float('HEAD_DOWN_FACE_REL_Y_SOFT', 0.54)
    obscured = eyes_obscured or eyes_not_detectable

    score_forward = _cfg_float('HEAD_POSE_SCORE_FORWARD', 9.0)
    score_side = _cfg_float('HEAD_POSE_SCORE_LOOKING_SIDE', 6.8)
    score_head_down = _cfg_float('HEAD_POSE_SCORE_HEAD_DOWN', 6.2)
    score_head_up = _cfg_float('HEAD_POSE_SCORE_HEAD_UP', 6.8)

    trunk_down = is_trunk_head_down_pose(
        pose_flags,
        pitch_deg=pitch_deg,
        face_rel_y_in_person=face_rel_y_in_person,
    )
    if trunk_down and (obscured or (pitch_adj is not None and pitch_adj >= pitch_soft)):
        return 'head_down', score_head_down, '躯干低头'
    if trunk_down and face_rel_y_in_person is not None and face_rel_y_in_person >= rel_soft:
        return 'head_down', score_head_down, '俯身看桌面'

    if not eyes_open:
        if is_head_down_evidence(
            pitch_deg=pitch_deg,
            pose_flags=flags,
            aspect_ratio=aspect_ratio,
            face_rel_y_in_person=face_rel_y_in_person,
            eyes_not_detectable=eyes_not_detectable,
            eyes_obscured=obscured,
        ):
            return 'head_down', score_head_down, '躯干低头(眼部闭合/不可见)'
        return 'looking_forward', score_forward, '眼部闭合且躯干未低头'

    # 明确非低头：pitch 校正后明显偏低，或骨架抬头
    if pitch_adj is not None and pitch_adj < pitch_down - 4.0:
        if yaw_deg is not None and abs(yaw_deg) >= yaw_side:
            side = 'looking_left' if yaw_deg < 0 else 'looking_right'
            return side, score_side, f'侧视 yaw={yaw_deg:.1f}°'
        return 'looking_forward', score_forward, f'抬头/正视 pitch_adj={pitch_adj:.1f}°'

    if pose_ok and pose_up and not pose_down:
        return 'head_up', score_head_up, '骨架抬头'

    if is_head_down_evidence(
        pitch_deg=pitch_deg,
        pose_flags=flags,
        aspect_ratio=aspect_ratio,
        face_rel_y_in_person=face_rel_y_in_person,
        eyes_not_detectable=eyes_not_detectable,
        eyes_obscured=obscured,
    ):
        return 'head_down', score_head_down, '多证据支持低头'

    if pitch_adj is not None and pitch_adj <= pitch_up:
        return 'head_up', score_head_up, f'pitch_adj={pitch_adj:.1f}°'

    if yaw_deg is not None and abs(yaw_deg) >= yaw_side:
        side = 'looking_left' if yaw_deg < 0 else 'looking_right'
        return side, score_side, f'偏航 yaw={yaw_deg:.1f}°'

    return 'looking_forward', score_forward, '默认抬头/正视'


def is_chat_like(
    *,
    state_type: str,
    behavior_cls: Optional[str] = None,
    chat_side_confirmed: bool = False,
) -> bool:
    """侧视/聊天语义：用于 harmonize 时避免被「高专注→正视」覆盖。"""
    if chat_side_confirmed:
        return True
    if behavior_cls == '左右聊天':
        return True
    return state_type in ('looking_left', 'looking_right')


def resolve_side_state_from_yaw(
    yaw_deg: Optional[float],
    *,
    yaw_side_deg: Optional[float] = None,
) -> Optional[str]:
    """由偏航角推断左/右转头 state_type。"""
    if yaw_deg is None:
        return None
    thr = yaw_side_deg if yaw_side_deg is not None else _cfg_float('HEAD_YAW_SIDE_DEG', 18.0)
    soft = thr * 0.55
    if yaw_deg <= -soft:
        return 'looking_left'
    if yaw_deg >= soft:
        return 'looking_right'
    return None


def reconcile_head_state(
    state_type: str,
    *,
    behavior_cls: Optional[str] = None,
    pitch_deg: Optional[float] = None,
    pose_flags: Optional[Dict[str, Any]] = None,
    aspect_ratio: Optional[float] = None,
    face_rel_y_in_person: Optional[float] = None,
) -> str:
    """纠正抬头被判为低头（含分类器「低头不看黑板」）。"""
    if state_type != 'head_down' and behavior_cls != '低头不看黑板':
        return state_type

    if behavior_cls == '认真听课':
        return 'looking_forward'

    if infer_head_down_from_face_geometry(
        aspect_ratio=aspect_ratio,
        pitch_deg=pitch_deg,
        face_rel_y_in_person=face_rel_y_in_person,
        face_bbox=(pose_flags or {}).get('faceBbox'),
        image_shape=(pose_flags or {}).get('imageShape'),
    ):
        return state_type
    if bool((pose_flags or {}).get('geoHeadDown')):
        return state_type if state_type == 'head_down' else 'head_down'

    if not is_head_down_evidence(
        pitch_deg=pitch_deg,
        pose_flags=pose_flags,
        aspect_ratio=aspect_ratio,
        face_rel_y_in_person=face_rel_y_in_person,
        eyes_not_detectable=bool((pose_flags or {}).get('eyesNotDetectable')),
        eyes_obscured=bool((pose_flags or {}).get('eyesObscured')),
    ):
        return 'looking_forward'

    flags = pose_flags or {}
    pitch_adj = adjust_pitch_for_camera(pitch_deg)
    pitch_soft = _cfg_float('HEAD_PITCH_DOWN_SOFT_DEG', 7.0)

    if flags.get('poseReliable') and flags.get('headUpPose') and not flags.get('headDownPose'):
        if pitch_adj is not None and pitch_adj < pitch_soft:
            return 'looking_forward'

    return state_type


def harmonize_monitor_output(
    *,
    state_type: str,
    attention_score: float,
    attention_level: str,
    behavior_cls: Optional[str] = None,
    behavior_cls_conf: Optional[float] = None,
    pitch_deg: Optional[float] = None,
    pose_flags: Optional[Dict[str, Any]] = None,
    aspect_ratio: Optional[float] = None,
    face_rel_y_in_person: Optional[float] = None,
    writing_confirmed: bool = False,
    phone_use_confirmed: bool = False,
    long_head_down: bool = False,
    long_eye_closed: bool = False,
    chat_side_confirmed: bool = False,
    stillness_confirmed: bool = False,
) -> Dict[str, Any]:
    """
    专注度与头部展示一致化，避免「高专注却显示低头」或「低头却分数很高」。
    写字确认时跳过低头 cap，并展示写字语义。
    """
    from app.services.attention_scoring import attention_level_from_score

    high_min = _cfg_float('HIGH_ATTENTION_MIN', 6.5)
    medium_min = _cfg_float('MEDIUM_ATTENTION_MIN', 3.5)
    cap_head_down = _cfg_float('ATTENTION_SCORE_CAP_HEAD_DOWN', 6.4)
    cap_eye = _cfg_float('ATTENTION_EYE_CLOSED_CAP', 3.5)
    cap_sleep = _cfg_float('ATTENTION_CAP_SLEEPING', 2.5)
    cap_chat = _cfg_float('ATTENTION_SCORE_CAP_CHAT', 5.5)
    cap_phone = _cfg_float('ATTENTION_SCORE_CAP_PHONE', 4.5)
    chat_like = is_chat_like(
        state_type=state_type,
        behavior_cls=behavior_cls,
        chat_side_confirmed=chat_side_confirmed,
    )

    head_down = is_head_down_evidence(
        pitch_deg=pitch_deg,
        pose_flags=pose_flags,
        aspect_ratio=aspect_ratio,
        face_rel_y_in_person=face_rel_y_in_person,
        eyes_not_detectable=bool((pose_flags or {}).get('eyesNotDetectable')),
        eyes_obscured=bool((pose_flags or {}).get('eyesObscured')),
        face_bbox=(pose_flags or {}).get('faceBbox'),
        image_shape=(pose_flags or {}).get('imageShape'),
    )
    if state_type == 'head_down':
        head_down = True
    if bool((pose_flags or {}).get('geoHeadDown')):
        head_down = True

    state = state_type
    behavior = behavior_cls
    posture = 'sitting_upright'
    head_orientation = '抬头/正视'

    if writing_confirmed:
        head_orientation = '低头(写字)'
        state = 'head_down'
        posture = 'writing'
        behavior = '写字/记笔记'
    elif phone_use_confirmed and not writing_confirmed:
        head_orientation = '低头(手机)'
        state = 'head_down'
        posture = 'using_phone'
        behavior = '玩手机'
    elif head_down:
        head_orientation = '低头'
        state = 'head_down'
        posture = 'slouching'
        if behavior is None or behavior == '认真听课':
            behavior = '低头不看黑板'
    elif state_type == 'head_up':
        head_orientation = '抬头'
        posture = 'leaning_back'
    elif chat_like or state_type in ('looking_left', 'looking_right'):
        head_orientation = '侧视'
        posture = 'turning_head'
        state = state_type if state_type in ('looking_left', 'looking_right') else state
        if behavior not in ('左右聊天',):
            behavior = behavior or '左右聊天'
    else:
        state = 'looking_forward'
        posture = 'sitting_upright'

    score = float(attention_score)

    if chat_like and not writing_confirmed and not phone_use_confirmed:
        score = min(score, cap_chat)

    if phone_use_confirmed and not writing_confirmed:
        score = min(score, cap_phone)

    if long_eye_closed:
        score = min(score, cap_eye)
    if stillness_confirmed and not writing_confirmed:
        score = min(score, medium_min + 0.5)
    if head_down and not writing_confirmed:
        score = min(score, cap_head_down)
        if long_head_down:
            score = min(score, medium_min)
    elif writing_confirmed:
        write_min = _cfg_float('WRITING_SCORE_FLOOR', 7.0)
        score = max(score, write_min)
    elif score >= high_min or attention_level == 'high':
        if not chat_like and not head_down:
            state = 'looking_forward'
            posture = 'sitting_upright'
            head_orientation = '抬头/正视'
            if behavior == '低头不看黑板':
                behavior = '认真听课'
            elif behavior is None and score >= high_min:
                behavior = '认真听课'
    elif behavior == '认真听课':
        state = 'looking_forward'
        head_orientation = '抬头/正视'
        posture = 'sitting_upright'
    elif behavior == '低头不看黑板' and not head_down and not writing_confirmed:
        state = 'looking_forward'
        head_orientation = '抬头/正视'
        posture = 'sitting_upright'
        if score >= medium_min + 1.0:
            behavior = '认真听课'

    if long_eye_closed:
        score = min(score, cap_sleep if stillness_confirmed else cap_eye)

    level = attention_level_from_score(score)

    return {
        'state_type': state,
        'attention_score': round(max(0.0, min(10.0, score)), 2),
        'attention_level': level,
        'behavior_cls': behavior,
        'posture_type': posture,
        'head_orientation': head_orientation,
        'head_down_active': head_down and not writing_confirmed,
        'writing_confirmed': writing_confirmed,
        'long_head_down': long_head_down,
        'long_eye_closed': long_eye_closed,
        'chat_side_confirmed': chat_side_confirmed,
        'phone_use_confirmed': phone_use_confirmed,
        'stillness_confirmed': stillness_confirmed,
    }
