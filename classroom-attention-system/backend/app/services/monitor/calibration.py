"""监控识别校准参数与距离/FOV 自适应配置。"""
from __future__ import annotations

import logging
from typing import Any, Dict

from app.config import Config

logger = logging.getLogger(__name__)

_calibration: Dict[str, Any] = {
    'min_face_area_ratio': 0.0045,
    'min_face_blur': 48.0,
    'min_match_confidence': 0.05,
    'min_match_margin': 0.03,
    'reid_similarity': 0.86,
    'reid_margin': 0.045,
    'id_confirm_min_votes': 2,
    'id_switch_min_votes': 4,
    'id_lock_sec': 2.8,
    'spatial_gate': 0.22,
    'spatial_switch_gate': 0.16,
    'cache_keep_sec': 5.2,
    'reid_update_min_conf': 0.18,
    'head_down_switch_extra_votes': 2,
    'live_face_conf_gate': 0.18,
    'face_reid_consistency_required': 1,
    'track_ttl_sec': 8.0,
    'track_match_score': 0.32,
    'spatial_identity_hold_sec': 45.0,
    'identity_vote_decay': 0.05,
    'result_hold_sec': 4.0,
    'monitor_min_face_px': 52,
    'monitor_min_face_area_ratio': 0.01,
}

_calibration_profile = 'manual'

_calibration_profiles: Dict[str, Dict[str, Any]] = {
    'classroom_near': {
        'min_face_area_ratio': 0.0060,
        'min_face_blur': 62.0,
        'min_match_confidence': 0.08,
        'min_match_margin': 0.055,
        'reid_similarity': 0.86,
        'reid_margin': 0.05,
        'id_confirm_min_votes': 2,
        'id_switch_min_votes': 4,
        'id_lock_sec': 2.4,
        'spatial_gate': 0.24,
        'spatial_switch_gate': 0.18,
    },
    'classroom_mid': {
        'min_face_area_ratio': 0.0045,
        'min_face_blur': 65.0,
        'min_match_confidence': 0.06,
        'min_match_margin': 0.03,
        'reid_similarity': 0.87,
        'reid_margin': 0.055,
        'id_confirm_min_votes': 2,
        'id_switch_min_votes': 5,
        'id_lock_sec': 10.0,
        'spatial_gate': 0.22,
        'spatial_switch_gate': 0.16,
        'cache_keep_sec': 12.0,
        'reid_update_min_conf': 0.2,
        'head_down_switch_extra_votes': 2,
        'live_face_conf_gate': 0.2,
        'face_reid_consistency_required': 1,
    },
    'classroom_far': {
        'min_face_area_ratio': 0.0030,
        'min_face_blur': 72.0,
        'min_match_confidence': 0.12,
        'min_match_margin': 0.08,
        'reid_similarity': 0.90,
        'reid_margin': 0.07,
        'id_confirm_min_votes': 3,
        'id_switch_min_votes': 6,
        'id_lock_sec': 3.6,
        'spatial_gate': 0.18,
        'spatial_switch_gate': 0.12,
        'cache_keep_sec': 6.0,
        'reid_update_min_conf': 0.24,
        'head_down_switch_extra_votes': 3,
        'live_face_conf_gate': 0.24,
        'face_reid_consistency_required': 1,
    },
}


def get_calibration_state() -> Dict[str, Any]:
    """内部模块读取可变校准字典。"""
    return _calibration


def get_calibration() -> Dict[str, Any]:
    payload = dict(_calibration)
    payload['profile'] = _calibration_profile
    payload['cameraDistanceM'] = float(getattr(Config, 'CAMERA_DISTANCE_M', 10.0))
    payload['cameraFovDeg'] = float(getattr(Config, 'CAMERA_FOV_DEG', 78.0))
    return payload


def update_calibration(data: dict) -> Dict[str, Any]:
    global _calibration_profile
    if not isinstance(data, dict):
        return get_calibration()
    profile = data.get('profile')
    if isinstance(profile, str) and profile in _calibration_profiles:
        _calibration.update(_calibration_profiles[profile])
        _calibration_profile = profile
    float_keys = {
        'min_face_area_ratio', 'min_face_blur', 'min_match_confidence',
        'min_match_margin', 'reid_similarity', 'reid_margin', 'id_lock_sec',
        'spatial_gate', 'spatial_switch_gate', 'cache_keep_sec', 'reid_update_min_conf',
        'live_face_conf_gate',
    }
    int_keys = {
        'id_confirm_min_votes', 'id_switch_min_votes',
        'head_down_switch_extra_votes', 'face_reid_consistency_required',
    }
    for k, v in data.items():
        if k in float_keys:
            try:
                _calibration[k] = float(v)
            except (TypeError, ValueError):
                logger.debug('忽略无效校准浮点值 %s=%r', k, v)
        elif k in int_keys:
            try:
                _calibration[k] = int(v)
            except (TypeError, ValueError):
                logger.debug('忽略无效校准整数值 %s=%r', k, v)
    if any(k in data for k in list(float_keys) + list(int_keys)):
        _calibration_profile = 'manual'
    return get_calibration()


def apply_startup_calibration_profile() -> None:
    global _calibration_profile
    profile = str(getattr(Config, 'RECOG_CALIBRATION_PROFILE', 'classroom_mid')).strip()
    if profile not in _calibration_profiles:
        profile = 'classroom_mid'

    distance_m = float(getattr(Config, 'CAMERA_DISTANCE_M', 10.0))
    fov_deg = float(getattr(Config, 'CAMERA_FOV_DEG', 78.0))
    if distance_m >= 15.0:
        profile = 'classroom_far'
    elif distance_m <= 6.0 and fov_deg <= 75.0:
        profile = 'classroom_near'
    elif profile not in _calibration_profiles:
        profile = 'classroom_mid'

    _calibration.update(_calibration_profiles.get(profile, _calibration_profiles['classroom_mid']))
    _calibration_profile = profile
    logger.info('[Calib] startup profile=%s, distance=%sm, fov=%sdeg', profile, distance_m, fov_deg)
