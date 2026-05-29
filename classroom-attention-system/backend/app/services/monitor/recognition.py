"""人脸特征比对与模板解析（从 face_service 解耦）。"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from app.config import Config
from app.services.monitor.calibration import get_calibration_state

logger = logging.getLogger(__name__)


def parse_registered_templates(known_entry) -> Tuple[List[List[float]], List[float]]:
    """解析数据库中的人脸录入 payload（CSV / JSON 多模板）。"""
    vectors: List[List[float]] = []
    quality_weights: List[float] = []

    if isinstance(known_entry, (bytearray, memoryview)):
        try:
            known_entry = bytes(known_entry)
        except Exception:
            return vectors, quality_weights
    if isinstance(known_entry, bytes):
        try:
            known_entry = known_entry.decode('utf-8')
        except Exception:
            return vectors, quality_weights

    if isinstance(known_entry, str):
        text = known_entry.strip()
        if not text:
            return vectors, quality_weights
        if text.startswith('{'):
            try:
                payload = json.loads(text)
                if isinstance(payload, dict):
                    proto = payload.get('prototype')
                    if isinstance(proto, list) and len(proto) > 0:
                        vectors.append([float(x) for x in proto])
                        quality_weights.append(1.0)
                    templates = payload.get('templates')
                    if isinstance(templates, list):
                        for t in templates:
                            if not isinstance(t, dict):
                                continue
                            vec = t.get('vector')
                            if not isinstance(vec, list) or len(vec) == 0:
                                continue
                            vectors.append([float(x) for x in vec])
                            q = t.get('quality', 0.8)
                            quality_weights.append(max(0.2, min(1.5, float(q))))
                    return vectors, quality_weights
            except json.JSONDecodeError:
                pass

        try:
            vec = [float(x) for x in text.split(',') if x != '']
            if vec:
                vectors.append(vec)
                quality_weights.append(1.0)
            return vectors, quality_weights
        except ValueError:
            return vectors, quality_weights

    if isinstance(known_entry, (list, np.ndarray)):
        vec = list(known_entry)
        if vec:
            vectors.append([float(x) for x in vec])
            quality_weights.append(1.0)
    return vectors, quality_weights


def recognition_threshold_for_dim(feature_dim: int) -> float:
    cfg_thr = float(getattr(Config, 'FACE_RECOGNITION_THRESHOLD', 0.40))
    if feature_dim <= 256:
        if cfg_thr > 0.55:
            return 0.42
        return max(0.30, min(0.55, cfg_thr))
    return cfg_thr if cfg_thr >= 0.50 else 0.85


def recognize_face_from_features(
    current_features,
    known_features_list: list,
    exclude_indices=None,
    distance_threshold: Optional[float] = None,
    min_margin_floor: Optional[float] = None,
    *,
    fast_bootstrap: bool = False,
) -> dict:
    """使用已提取特征向量比对，支持多模板与区分度门控。"""
    excluded = set(exclude_indices or [])
    if current_features is None:
        return {'matched': False, 'error': '未检测到人脸'}

    cur_arr = np.array(current_features, dtype=np.float32)
    cur_norm = float(np.linalg.norm(cur_arr))
    if cur_norm <= 1e-8:
        return {'matched': False, 'error': '零向量'}
    cur_normed = cur_arr / cur_norm
    feat_dim = int(len(cur_normed))

    gallery_dim = None
    for known in known_features_list:
        vecs, _ = parse_registered_templates(known)
        if vecs and len(vecs[0]) > 0:
            gallery_dim = len(vecs[0])
            break
    if gallery_dim is not None and abs(gallery_dim - feat_dim) > 64:
        return {
            'matched': False,
            'rejectReason': 'feature_version_mismatch',
            'error': f'特征维度不一致(库{gallery_dim} vs 当前{feat_dim})，请重新录入人脸',
            'features': current_features,
        }

    best_match = -1
    best_sim = -1.0
    second_sim = -1.0

    for idx, known in enumerate(known_features_list):
        if idx in excluded:
            continue
        template_vectors, quality_weights = parse_registered_templates(known)
        if len(template_vectors) == 0:
            continue

        cand_best_sim = -1.0
        for i, known_vec in enumerate(template_vectors):
            k_arr = np.array(known_vec, dtype=np.float32)
            k_norm = float(np.linalg.norm(k_arr))
            if k_norm <= 1e-8:
                continue
            k_normed = k_arr / k_norm
            min_len = min(len(cur_normed), len(k_normed))
            sim = float(np.dot(cur_normed[:min_len], k_normed[:min_len]))
            q = quality_weights[i] if i < len(quality_weights) else 1.0
            weighted_sim = sim * max(0.75, (0.85 + 0.15 * q))
            if weighted_sim > cand_best_sim:
                cand_best_sim = weighted_sim

        if cand_best_sim > best_sim:
            second_sim = best_sim
            best_sim = cand_best_sim
            best_match = idx
        elif cand_best_sim > second_sim:
            second_sim = cand_best_sim

    best_distance = 1.0 - best_sim
    second_distance = 1.0 - second_sim if second_sim >= 0 else float('inf')
    margin = best_sim - second_sim if second_sim >= 0 else 1.0
    distance_gap = (
        float(second_distance - best_distance)
        if second_distance < float('inf')
        else 1.0
    )

    threshold = (
        float(distance_threshold)
        if distance_threshold is not None
        else recognition_threshold_for_dim(feat_dim)
    )
    _calibration = get_calibration_state()
    gallery_size = max(1, len(known_features_list))
    small_gallery_size = int(getattr(Config, 'FACE_RECOGNITION_SMALL_GALLERY_SIZE', 8))
    is_small_gallery = gallery_size <= max(1, small_gallery_size)
    margin_scale = float(
        getattr(
            Config,
            'FACE_RECOGNITION_MARGIN_SCALE_SMALL_GALLERY' if is_small_gallery else 'FACE_RECOGNITION_MARGIN_SCALE_LARGE_GALLERY',
            0.35 if is_small_gallery else 0.6,
        )
    )
    dynamic_floor = float(
        getattr(
            Config,
            'FACE_RECOGNITION_MIN_MARGIN_FLOOR_SMALL' if is_small_gallery else 'FACE_RECOGNITION_MIN_MARGIN_FLOOR_LARGE',
            0.008 if is_small_gallery else 0.02,
        )
    )
    margin_threshold_factor = float(getattr(Config, 'FACE_RECOGNITION_MIN_MARGIN_THRESHOLD_FACTOR', 0.02))
    min_margin = max(dynamic_floor, threshold * max(0.0, margin_threshold_factor))
    min_confidence = float(_calibration.get('min_match_confidence', 0.06))
    if fast_bootstrap:
        min_confidence = min(min_confidence, 0.04)
        min_margin = max(min_margin * 0.55, dynamic_floor)
    min_margin = max(min_margin, float(_calibration.get('min_match_margin', 0.045)) * margin_scale)
    if is_small_gallery:
        min_margin = min(min_margin, 0.012)
    if min_margin_floor is not None:
        min_margin = max(min_margin, float(min_margin_floor))

    matched_by_distance_margin = (best_distance < threshold) and (margin >= min_margin)
    matched = matched_by_distance_margin
    reject_reason = None

    if best_match >= 0 and gallery_size == 1 and best_distance < threshold:
        matched = True
        reject_reason = None
    elif best_match >= 0 and is_small_gallery and best_distance < threshold:
        if distance_gap >= 0.02 or margin >= min_margin:
            matched = True
            reject_reason = None
        elif best_distance <= threshold * 0.72:
            matched = True
            reject_reason = None
    elif best_match >= 0 and best_distance < threshold * 0.68:
        matched = True
        reject_reason = None
    elif (
        best_match >= 0
        and is_small_gallery
        and margin >= max(min_margin, 0.08)
        and best_distance < threshold * 1.15
    ):
        matched = True
        reject_reason = None

    if matched:
        confidence = round(max(0, (threshold - best_distance) / threshold), 4)
        if confidence < min_confidence:
            strong_margin = margin >= max(min_margin * 2.0, 0.08)
            strong_gap = distance_gap >= 0.06
            if strong_margin or strong_gap:
                confidence = round(max(min_confidence, min(0.42, margin * 0.85)), 4)
            else:
                matched = False
                confidence = 0.0
                reject_reason = 'low_confidence'
    else:
        confidence = 0.0
        if best_distance >= threshold:
            reject_reason = 'distance_too_far'
        elif margin < min_margin:
            reject_reason = 'margin_too_small'
        else:
            reject_reason = 'distance_or_margin'
        logger.debug(
            'recognize rejected dist=%.4f margin=%.4f reason=%s',
            best_distance, margin, reject_reason,
        )

    return {
        'matched': matched,
        'matchIndex': best_match if matched else -1,
        'distance': round(best_distance, 6),
        'secondDistance': round(second_distance, 6) if second_distance < float('inf') else None,
        'distanceMargin': round(margin, 6),
        'confidence': confidence,
        'rejectReason': reject_reason,
        'features': current_features,
    }
