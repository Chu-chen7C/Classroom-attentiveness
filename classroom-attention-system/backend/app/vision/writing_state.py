"""Writing scene detection: pose + wrist zone + micro hand motion."""
from __future__ import annotations

from collections import defaultdict, deque
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from app.config import Config
from app.vision.head_orientation import adjust_pitch_for_camera, is_head_down_evidence


def _cfg_float(name: str, default: float) -> float:
    return float(getattr(Config, name, default))


_wrist_history: Dict[int, deque] = defaultdict(lambda: deque(maxlen=12))


def _kp_point(keypoints: List[Any], idx: int) -> Optional[Tuple[float, float]]:
    if not keypoints or idx >= len(keypoints):
        return None
    pt = keypoints[idx]
    if pt is None or len(pt) < 2:
        return None
    try:
        x, y = float(pt[0]), float(pt[1])
    except (TypeError, ValueError):
        return None
    if abs(x) < 1e-6 and abs(y) < 1e-6:
        return None
    return x, y


def _wrist_in_desk_band(
    keypoints: List[Any],
    person_bbox: Tuple[int, int, int, int],
) -> bool:
    px, py, pw, ph = map(int, person_bbox)
    if ph <= 0 or pw <= 0:
        return False
    y_lo = py + int(ph * _cfg_float('WRITING_DESK_BAND_Y_MIN', 0.55))
    y_hi = py + int(ph * _cfg_float('WRITING_DESK_BAND_Y_MAX', 0.88))
    for idx in (9, 10):
        pt = _kp_point(keypoints, idx)
        if pt is None:
            continue
        if y_lo <= pt[1] <= y_hi:
            return True
    return False


def _head_down_mild_for_writing(
    *,
    pitch_deg: Optional[float],
    pose_flags: Optional[Dict[str, Any]],
    aspect_ratio: Optional[float],
    face_rel_y_in_person: Optional[float],
) -> bool:
    pitch_adj = adjust_pitch_for_camera(pitch_deg)
    mild_min = _cfg_float('WRITING_PITCH_MILD_MIN_DEG', 10.0)
    mild_max = _cfg_float('WRITING_PITCH_MILD_MAX_DEG', 35.0)
    if pitch_adj is not None and mild_min <= pitch_adj <= mild_max:
        return True
    flags = pose_flags or {}
    if flags.get('poseReliable') and flags.get('headDownPose'):
        rel_y = face_rel_y_in_person
        if rel_y is not None and rel_y >= _cfg_float('WRITING_FACE_REL_Y_MIN', 0.52):
            return True
    return is_head_down_evidence(
        pitch_deg=pitch_deg,
        pose_flags=pose_flags,
        aspect_ratio=aspect_ratio,
        face_rel_y_in_person=face_rel_y_in_person,
    )


def _micro_motion_score(track_id: int, keypoints: List[Any]) -> float:
    lw = _kp_point(keypoints, 9)
    rw = _kp_point(keypoints, 10)
    wrist = lw or rw
    if wrist is None:
        return 0.0
    hist = _wrist_history[int(track_id)]
    hist.append(wrist)
    if len(hist) < 4:
        return 0.0

    xs = [p[0] for p in hist]
    ys = [p[1] for p in hist]
    x_range = max(xs) - min(xs)
    y_range = max(ys) - min(ys)
    amp = (x_range * x_range + y_range * y_range) ** 0.5

    zero_cross = 0
    dxs = [xs[i] - xs[i - 1] for i in range(1, len(xs))]
    for i in range(1, len(dxs)):
        if dxs[i - 1] * dxs[i] < 0:
            zero_cross += 1

    amp_min = _cfg_float('WRITING_MICRO_MOTION_AMP_MIN', 3.0)
    amp_max = _cfg_float('WRITING_MICRO_MOTION_AMP_MAX', 45.0)
    if amp < amp_min or amp > amp_max:
        return 0.0
    amp_score = min(1.0, amp / max(amp_min * 3, 12.0))
    zc_score = min(1.0, zero_cross / 2.0)
    return round(0.55 * amp_score + 0.45 * zc_score, 4)


def evaluate_writing_frame(
    track_id: Optional[int],
    keypoints: List[Any],
    person_bbox: Optional[Tuple[int, int, int, int]],
    *,
    pitch_deg: Optional[float] = None,
    pose_flags: Optional[Dict[str, Any]] = None,
    aspect_ratio: Optional[float] = None,
    face_rel_y_in_person: Optional[float] = None,
    hand_raised: bool = False,
    eye_closed: bool = False,
    write_motion_ema: float = 0.0,
    detection_flags: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Single-frame writing evidence. Temporal confirmation is done in face_service.
    """
    if track_id is None or not keypoints or person_bbox is None:
        return {
            'writing_frame_score': 0.0,
            'head_down_mild': False,
            'wrist_in_desk_band': False,
            'micro_motion_score': 0.0,
            'desk_motion_score': round(float(write_motion_ema), 4),
        }

    head_mild = _head_down_mild_for_writing(
        pitch_deg=pitch_deg,
        pose_flags=pose_flags,
        aspect_ratio=aspect_ratio,
        face_rel_y_in_person=face_rel_y_in_person,
    )
    wrist_band = _wrist_in_desk_band(keypoints, person_bbox)
    micro = _micro_motion_score(int(track_id), keypoints)
    desk_motion = min(1.0, float(write_motion_ema) / max(_cfg_float('WRITING_DESK_MOTION_EMA_MIN', 0.038), 1e-6))

    det = detection_flags or {}
    pen_near = bool(det.get('penNear'))
    book_near = bool(det.get('bookNear'))
    require_pen = bool(getattr(Config, 'BEHAVIOR_REQUIRE_PEN_FOR_WRITING', True))

    score = 0.0
    if head_mild:
        score += 0.22
    if wrist_band:
        score += 0.20
    score += 0.18 * micro
    score += 0.15 * desk_motion
    if pen_near:
        score += _cfg_float('BEHAVIOR_DET_PEN_BOOK_WRITING_BOOST', 0.28)
    if book_near:
        score += _cfg_float('BEHAVIOR_DET_PEN_BOOK_WRITING_BOOST', 0.22) * 0.35
    if pen_near and book_near:
        score += 0.10
    if hand_raised or eye_closed:
        score *= 0.35

    frame_thr = _cfg_float('WRITING_FRAME_SCORE_THRESHOLD', 0.45)
    if require_pen:
        frame_thr = max(frame_thr, 0.52)
    writing_active = score >= frame_thr
    if require_pen and not pen_near:
        writing_active = False
        score = min(score, frame_thr - 0.05)

    return {
        'writing_frame_score': round(score, 4),
        'writing_frame_active': writing_active,
        'pen_required': require_pen,
        'head_down_mild': head_mild,
        'wrist_in_desk_band': wrist_band,
        'micro_motion_score': micro,
        'desk_motion_score': round(desk_motion, 4),
        'pen_near': pen_near,
        'book_near': book_near,
    }


def confirm_writing(
    track_id: Optional[int],
    writing_active_streak_sec: float,
    frame_eval: Dict[str, Any],
) -> bool:
    if track_id is None:
        return False
    confirm_sec = _cfg_float('WRITING_CONFIRM_DURATION_SEC', 1.5)
    if writing_active_streak_sec < confirm_sec:
        return False
    if not bool(frame_eval.get('writing_frame_active')):
        return False
    if bool(getattr(Config, 'BEHAVIOR_REQUIRE_PEN_FOR_WRITING', True)):
        return bool(frame_eval.get('pen_near'))
    return True


def prune_stale_writing_buffers(now_ts: float, active_track_ids: set, max_idle_sec: float = 8.0) -> None:
    stale = [tid for tid in list(_wrist_history.keys()) if tid not in active_track_ids]
    for tid in stale:
        _wrist_history.pop(tid, None)
