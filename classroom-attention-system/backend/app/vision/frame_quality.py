"""监控帧质量评估：遮挡/失焦/异常画面时禁止沿用旧检测结果。"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np

from app.config import Config


def _cfg_float(name: str, default: float) -> float:
    return float(getattr(Config, name, default))


def assess_monitor_frame(image_bgr: np.ndarray) -> Dict[str, Any]:
    """
    判断当前帧是否适合做人脸/专注度分析。
    手挡镜头、全黑、严重失焦时返回 acceptable=False。
    """
    if image_bgr is None or image_bgr.size == 0:
        return {'acceptable': False, 'reason': 'empty_frame', 'metrics': {}}

    if len(image_bgr.shape) == 3:
        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    else:
        gray = image_bgr

    h, w = gray.shape[:2]
    if h < 32 or w < 32:
        return {'acceptable': False, 'reason': 'too_small', 'metrics': {}}

    mean_luma = float(gray.mean())
    std_luma = float(gray.std())
    lap = cv2.Laplacian(gray, cv2.CV_64F)
    lap_var = float(lap.var())

    # 分块 Laplacian：遮挡时常出现大面积极低纹理区域
    grid = 4
    block_vars = []
    for gy in range(grid):
        for gx in range(grid):
            y0 = gy * h // grid
            y1 = (gy + 1) * h // grid
            x0 = gx * w // grid
            x1 = (gx + 1) * w // grid
            patch = gray[y0:y1, x0:x1]
            if patch.size < 16:
                continue
            block_vars.append(float(cv2.Laplacian(patch, cv2.CV_64F).var()))
    low_texture_ratio = 0.0
    if block_vars:
        thr = _cfg_float('MONITOR_BLOCK_LAPLACIAN_MIN', 18.0)
        low_texture_ratio = sum(1 for v in block_vars if v < thr) / float(len(block_vars))

    min_luma = _cfg_float('MONITOR_FRAME_MIN_LUMA', 18.0)
    max_luma = _cfg_float('MONITOR_FRAME_MAX_LUMA', 252.0)
    min_std = _cfg_float('MONITOR_FRAME_MIN_STD', 8.0)
    min_lap = _cfg_float('MONITOR_FRAME_MIN_LAPLACIAN', 22.0)
    max_low_texture = _cfg_float('MONITOR_MAX_LOW_TEXTURE_BLOCK_RATIO', 0.82)
    # 过曝/高亮场景下全帧 Laplacian 偏低，易误判 uniform_scene/out_of_focus
    bright_scene_luma = _cfg_float('MONITOR_BRIGHT_SCENE_LUMA', 210.0)

    metrics = {
        'mean_luma': round(mean_luma, 2),
        'std_luma': round(std_luma, 2),
        'laplacian_var': round(lap_var, 2),
        'low_texture_ratio': round(low_texture_ratio, 3),
    }

    if mean_luma < min_luma:
        return {'acceptable': False, 'reason': 'too_dark', 'metrics': metrics}
    if mean_luma > max_luma:
        return {'acceptable': False, 'reason': 'too_bright', 'metrics': metrics}

    bright_scene = mean_luma >= bright_scene_luma

    # 逆光：边缘亮、中心相对暗 — 放宽全帧 Laplacian 误判，仍允许继续检测
    backlight_detected = False
    if h >= 64 and w >= 64:
        cy0, cy1 = h // 4, 3 * h // 4
        cx0, cx1 = w // 4, 3 * w // 4
        center = gray[cy0:cy1, cx0:cx1]
        edge_mask = np.ones_like(gray, dtype=bool)
        edge_mask[cy0:cy1, cx0:cx1] = False
        edge = gray[edge_mask]
        if center.size > 0 and edge.size > 0:
            center_mean = float(center.mean())
            edge_mean = float(edge.mean())
            ratio_thr = _cfg_float('MONITOR_BACKLIGHT_CENTER_DARK_RATIO', 0.72)
            min_edge_luma = _cfg_float('MONITOR_BACKLIGHT_EDGE_LUMA_MIN', 185.0)
            if edge_mean >= min_edge_luma and center_mean < edge_mean * ratio_thr:
                backlight_detected = True
                metrics['backlight'] = True
                metrics['center_luma'] = round(center_mean, 2)
                metrics['edge_luma'] = round(edge_mean, 2)
                bright_scene = True

    if not bright_scene:
        if std_luma < min_std and lap_var < min_lap * 1.4:
            return {'acceptable': False, 'reason': 'uniform_scene', 'metrics': metrics}
        if lap_var < min_lap:
            return {'acceptable': False, 'reason': 'out_of_focus', 'metrics': metrics}
        if low_texture_ratio >= max_low_texture and lap_var < min_lap * 2.2:
            return {'acceptable': False, 'reason': 'camera_occluded', 'metrics': metrics}
    elif backlight_detected:
        # 逆光场景：仅极端失焦才拒绝
        if lap_var < min_lap * 0.35:
            return {'acceptable': False, 'reason': 'out_of_focus', 'metrics': metrics}

    return {'acceptable': True, 'reason': 'ok', 'metrics': metrics}


def validate_face_detection(
    image_bgr: np.ndarray,
    bbox: Tuple[int, int, int, int],
    *,
    yunet_confidence: Optional[float] = None,
    has_landmarks: bool = False,
    relaxed: bool = False,
) -> Dict[str, Any]:
    """过滤手掌/模糊块等误检「人脸」；relaxed 用于远景/小脸，减少漏检。"""
    x, y, w, h = map(int, bbox)
    ih, iw = image_bgr.shape[:2]
    x = max(0, min(x, iw - 1))
    y = max(0, min(y, ih - 1))
    w = max(1, min(w, iw - x))
    h = max(1, min(h, ih - y))
    roi = image_bgr[y:y + h, x:x + w]
    if roi.size == 0:
        return {'valid': False, 'reason': 'empty_roi'}

    aspect = w / float(h)
    min_aspect = _cfg_float('MONITOR_FACE_MIN_ASPECT', 0.62)
    max_aspect = _cfg_float('MONITOR_FACE_MAX_ASPECT', 1.55)
    if aspect < min_aspect or aspect > max_aspect:
        return {'valid': False, 'reason': 'bad_aspect', 'aspect': round(aspect, 3)}

    if yunet_confidence is not None:
        min_yunet = _cfg_float('MONITOR_FACE_MIN_YUNET_SCORE', 0.45)
        if relaxed:
            min_yunet = min(min_yunet, _cfg_float('MONITOR_FACE_MIN_YUNET_SCORE_RELAXED', 0.36))
        if float(yunet_confidence) < min_yunet:
            return {'valid': False, 'reason': 'low_yunet_score', 'yunet': float(yunet_confidence)}

    require_lm = _cfg_bool('MONITOR_FACE_REQUIRE_LANDMARKS', True)
    if relaxed:
        require_lm = False
    if require_lm and yunet_confidence is not None and not has_landmarks:
        # 高置信 YuNet 框允许缺少完整五点（侧脸/远景）
        if float(yunet_confidence) < _cfg_float('MONITOR_FACE_LANDMARKS_OPTIONAL_MIN_SCORE', 0.48):
            return {'valid': False, 'reason': 'no_landmarks'}

    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if len(roi.shape) == 3 else roi
    blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    min_blur = _cfg_float('MONITOR_FACE_MIN_BLUR', 42.0)
    if relaxed:
        min_blur = min(min_blur, _cfg_float('MONITOR_FACE_MIN_BLUR_RELAXED', 32.0))
    if blur < min_blur:
        return {'valid': False, 'reason': 'low_blur', 'blur': round(blur, 2)}

    return {'valid': True, 'reason': 'ok', 'blur': round(blur, 2)}


def _cfg_bool(name: str, default: bool) -> bool:
    return bool(getattr(Config, name, default))
