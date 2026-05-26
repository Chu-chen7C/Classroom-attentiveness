"""Eye open/closed via EAR (MediaPipe FaceMesh) with Haar fallback."""
from __future__ import annotations

import logging
import threading
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np

from app.config import Config

logger = logging.getLogger('EyeAnalysis')

_mp_lock = threading.Lock()
_mp_face_mesh = None
_mp_ready = False
_mp_failed = False

# MediaPipe FaceMesh indices (refine_landmarks=True)
_LEFT_EYE_IDS = (33, 160, 158, 133, 153, 144)
_RIGHT_EYE_IDS = (362, 385, 387, 263, 373, 380)


def _cfg_float(name: str, default: float) -> float:
    return float(getattr(Config, name, default))


def _init_face_mesh() -> bool:
    global _mp_face_mesh, _mp_ready, _mp_failed
    if _mp_ready and _mp_face_mesh is not None:
        return True
    if _mp_failed:
        return False
    if not getattr(Config, 'EYE_EAR_ENABLED', True):
        _mp_failed = True
        return False
    with _mp_lock:
        if _mp_ready and _mp_face_mesh is not None:
            return True
        if _mp_failed:
            return False
        try:
            import mediapipe as mp
            _mp_face_mesh = mp.solutions.face_mesh.FaceMesh(
                static_image_mode=True,
                max_num_faces=1,
                refine_landmarks=True,
                min_detection_confidence=0.5,
                min_tracking_confidence=0.5,
            )
            _mp_ready = True
            logger.info('[EyeAnalysis] MediaPipe FaceMesh ready')
            return True
        except Exception as exc:
            _mp_failed = True
            logger.info('[EyeAnalysis] MediaPipe unavailable, Haar fallback: %s', exc)
            return False


def _eye_aspect_ratio(landmarks_xy: np.ndarray, indices: Tuple[int, ...]) -> float:
    pts = landmarks_xy[list(indices)]
    if len(pts) < 6:
        return 1.0
    p1, p2, p3, p4, p5, p6 = pts
    vert_a = float(np.linalg.norm(p2 - p6))
    vert_b = float(np.linalg.norm(p3 - p5))
    horiz = float(np.linalg.norm(p1 - p4))
    if horiz < 1e-6:
        return 1.0
    return (vert_a + vert_b) / (2.0 * horiz)


def _ear_from_mediapipe(face_bgr: np.ndarray) -> Optional[Dict[str, Any]]:
    if not _init_face_mesh() or _mp_face_mesh is None:
        return None
    if face_bgr is None or face_bgr.size == 0:
        return None
    h, w = face_bgr.shape[:2]
    if h < 24 or w < 24:
        return None
    rgb = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2RGB)
    result = _mp_face_mesh.process(rgb)
    if not result.multi_face_landmarks:
        return None
    lm = result.multi_face_landmarks[0].landmark
    pts = np.array([(p.x * w, p.y * h) for p in lm], dtype=np.float32)
    left_ear = _eye_aspect_ratio(pts, _LEFT_EYE_IDS)
    right_ear = _eye_aspect_ratio(pts, _RIGHT_EYE_IDS)
    ear_avg = (left_ear + right_ear) / 2.0
    return {
        'left_ear': round(left_ear, 4),
        'right_ear': round(right_ear, 4),
        'ear_avg': round(ear_avg, 4),
        'source': 'mediapipe',
    }


def _haar_eye_status(gray, cascade_eye, h: int, w: int, blur_val: float) -> Dict[str, Any]:
    eye_count = -1
    if cascade_eye is not None and h > 30 and w > 30:
        upper = gray[0:int(h * 0.62), :]
        eyes = cascade_eye.detectMultiScale(
            upper, scaleFactor=1.1, minNeighbors=5, minSize=(12, 12),
        )
        eye_count = len(eyes)
    blur_max = _cfg_float('HEAD_POSE_EYE_CLOSED_BLUR_MAX', 85.0)
    if eye_count == 0 and blur_val < blur_max:
        return {
            'eye_status': 'not_detected',
            'ear_avg': 0.12,
            'source': 'haar',
            'eye_count': 0,
            'eyes_not_detectable': True,
        }
    if eye_count == 1 and blur_val < blur_max + 35:
        return {'eye_status': 'single_closed', 'ear_avg': 0.17, 'source': 'haar', 'eye_count': 1}
    return {'eye_status': 'open', 'ear_avg': 0.26, 'source': 'haar', 'eye_count': max(0, eye_count)}


def classify_eye_status_from_ear(ear_avg: float, left_ear: float, right_ear: float) -> str:
    both_thr = _cfg_float('EYE_EAR_BOTH_CLOSED_THRESHOLD', 0.18)
    single_thr = _cfg_float('EYE_EAR_SINGLE_CLOSED_THRESHOLD', 0.21)
    if ear_avg < both_thr:
        return 'both_closed'
    if min(left_ear, right_ear) < single_thr:
        return 'single_closed'
    return 'open'


def analyze_eyes(
    face_region: np.ndarray,
    cascade_eye=None,
) -> Dict[str, Any]:
    """
    Returns eye_status, ear metrics, eye_count, source.
    """
    if face_region is None or face_region.size == 0:
        return {
            'eye_status': 'not_detected',
            'ear_avg': None,
            'left_ear': None,
            'right_ear': None,
            'eye_count': 0,
            'source': 'none',
            'blur_value': 0.0,
            'eyes_not_detectable': True,
        }

    if len(face_region.shape) == 3:
        gray = cv2.cvtColor(face_region, cv2.COLOR_BGR2GRAY)
    else:
        gray = face_region.copy()
    h, w = gray.shape[:2]
    blur_val = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    mp_result = _ear_from_mediapipe(face_region)
    if mp_result is not None:
        status = classify_eye_status_from_ear(
            mp_result['ear_avg'],
            mp_result['left_ear'],
            mp_result['right_ear'],
        )
        return {
            'eye_status': status,
            'ear_avg': mp_result['ear_avg'],
            'left_ear': mp_result['left_ear'],
            'right_ear': mp_result['right_ear'],
            'eye_count': 2 if status == 'open' else (1 if status == 'single_closed' else 0),
            'source': mp_result['source'],
            'blur_value': round(blur_val, 2),
            'eyes_not_detectable': False,
        }

    haar = _haar_eye_status(gray, cascade_eye, h, w, blur_val)
    eyes_nd = bool(haar.get('eyes_not_detectable')) or haar.get('eye_count', -1) == 0
    return {
        'eye_status': haar['eye_status'],
        'ear_avg': haar.get('ear_avg'),
        'left_ear': None,
        'right_ear': None,
        'eye_count': haar.get('eye_count', -1),
        'source': haar['source'],
        'blur_value': round(blur_val, 2),
        'eyes_not_detectable': eyes_nd,
    }
