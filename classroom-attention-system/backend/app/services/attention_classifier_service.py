"""
课堂行为分类器：人体 ROI 推理 + 轨迹级 3 秒窗内 αᵢ 加权专注度融合。

与 face_service 配合：优先使用 person_bbox，缺失时由人脸框扩展为上半身近似 ROI。
"""
from __future__ import annotations

import logging
import threading
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

import numpy as np

from app.config import Config
from app.paths import backend_dir
from app.services.attention_scoring import compute_window_attention_score

logger = logging.getLogger('AttentionClassifier')

_init_lock = threading.Lock()
_model = None
_model_ready = False
_model_init_failed = False
_model_path: Optional[str] = None

# 四分类标签（与 train_attention_state_classifier.py 一致）
CLASS_LABELS = (
    '低头不看黑板',
    '认真听课',
    '左右聊天',
    '其他行为',
)

# 分类标签 -> 监控 state_type（兼容现有前端）
CLASS_TO_STATE_TYPE: Dict[str, str] = {
    '认真听课': 'looking_forward',
    '低头不看黑板': 'head_down',
    '左右聊天': 'looking_right',
    '其他行为': 'looking_forward',
}

CLASS_TO_POSTURE: Dict[str, str] = {
    '认真听课': 'sitting_upright',
    '低头不看黑板': 'slouching',
    '左右聊天': 'turning_head',
    '其他行为': 'sitting_upright',
}

# track_id -> deque[(ts, label, conf)]
_fusion_buffers: Dict[int, Deque[Tuple[float, str, float]]] = {}


def _discover_model_path() -> Optional[Path]:
    root = Path(backend_dir())

    explicit = str(getattr(Config, 'ATTENTION_CLS_MODEL_PATH', '') or '').strip()
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            p = root / explicit
        if p.is_file():
            return p.resolve()
        logger.warning('[AttentionCls] 配置的模型不存在: %s', explicit)

    # 交付用固定权重：随仓库/交付包分发，避免「按修改时间取最新」选到劣质模型
    pinned = root / 'models' / 'attention_cls_best.pt'
    if pinned.is_file():
        return pinned.resolve()

    candidates: List[Path] = []
    search_roots = [
        root / 'runs' / 'classify' / 'runs' / 'attention_cls',
        root / 'runs' / 'attention_cls',
        root / 'models',
    ]
    for base in search_roots:
        if not base.exists():
            continue
        candidates.extend(base.rglob('best.pt'))

    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    logger.warning(
        '[AttentionCls] 未找到固定权重 models/attention_cls_best.pt，'
        '回退到按修改时间选择（不保证最优）: %s', candidates[0]
    )
    return candidates[0].resolve()


def is_enabled() -> bool:
    if not getattr(Config, 'ATTENTION_CLS_ENABLED', True):
        return False
    return _init_model()


def get_model_path() -> Optional[str]:
    _init_model()
    return _model_path


def _init_model() -> bool:
    global _model, _model_ready, _model_path, _model_init_failed
    if _model_ready and _model is not None:
        return True
    if _model_init_failed:
        return False
    if not getattr(Config, 'ATTENTION_CLS_ENABLED', True):
        return False

    with _init_lock:
        if _model_ready and _model is not None:
            return True
        if _model_init_failed:
            return False
        path = _discover_model_path()
        if path is None:
            _model_init_failed = True
            logger.info('[AttentionCls] 未找到 best.pt，将使用启发式 head_pose（可设置 ATTENTION_CLS_MODEL_PATH）')
            return False
        try:
            from ultralytics import YOLO
            _model = YOLO(str(path))
            _model_path = str(path)
            _model_ready = True
            logger.info('[AttentionCls] 已加载分类模型: %s', _model_path)
            return True
        except Exception as e:
            _model_init_failed = True
            logger.warning('[AttentionCls] 加载失败: %s', e)
            return False


def crop_person_roi(
    image_bgr: np.ndarray,
    face_bbox: Tuple[int, int, int, int],
    person_bbox: Optional[Tuple[int, int, int, int]] = None,
) -> Optional[np.ndarray]:
    """裁切人体/上半身 ROI，带边界 padding。"""
    if image_bgr is None or image_bgr.size == 0:
        return None
    ih, iw = image_bgr.shape[:2]

    if person_bbox is not None:
        px, py, pw, ph = map(int, person_bbox)
    else:
        fx, fy, fw, fh = map(int, face_bbox)
        if fw <= 0 or fh <= 0:
            return None
        pad_x = int(fw * 0.35)
        pad_top = int(fh * 0.25)
        px = max(0, fx - pad_x)
        py = max(0, fy - pad_top)
        pw = min(iw - px, int(fw * 2.4))
        ph = min(ih - py, int(fh * 3.8))

    if pw < 24 or ph < 24:
        return None

    pad_ratio = float(getattr(Config, 'ATTENTION_CLS_ROI_PAD_RATIO', 0.06))
    pad_x = int(pw * pad_ratio)
    pad_y = int(ph * pad_ratio)
    x1 = max(0, px - pad_x)
    y1 = max(0, py - pad_y)
    x2 = min(iw, px + pw + pad_x)
    y2 = min(ih, py + ph + pad_y)
    if x2 <= x1 or y2 <= y1:
        return None
    roi = image_bgr[y1:y2, x1:x2]
    return roi if roi.size > 0 else None


def _predict_roi(roi_bgr: np.ndarray, imgsz: int) -> Tuple[str, float, Dict[str, float]]:
    if not _init_model() or _model is None:
        return '其他行为', 0.0, {}

    result = _model.predict(source=roi_bgr, imgsz=imgsz, verbose=False)[0]
    probs = result.probs
    pred_idx = int(probs.top1)
    label = str(result.names[pred_idx])
    conf = float(probs.top1conf)

    conf_thr = float(getattr(Config, 'ATTENTION_CLS_CONF_THRESHOLD', 0.55))
    chat_thr = float(getattr(Config, 'ATTENTION_CLS_CHAT_CONF_THRESHOLD', 0.42))
    if label == '左右聊天':
        if conf < chat_thr:
            label = '其他行为'
    elif conf < conf_thr:
        label = '其他行为'

    prob_map: Dict[str, float] = {}
    if hasattr(probs, 'data'):
        data = probs.data.cpu().numpy().tolist()
        for i, name in result.names.items():
            if i < len(data):
                prob_map[str(name)] = round(float(data[i]), 4)

    return label, conf, prob_map


def score_from_label(
    label: str,
    *,
    writing_active: bool = False,
    sleeping_on_desk: bool = False,
    hand_raised: bool = False,
) -> float:
    """单帧近似分（兼容旧调用）；实时监控以窗内 compute_window_attention_score 为准。"""
    buf: Deque[Tuple[float, str, float]] = deque([(0.0, label, 0.85)])
    _, score, _ = compute_window_attention_score(
        buf,
        writing_active=writing_active,
        sleeping_on_desk=sleeping_on_desk,
        hand_raised=hand_raised,
    )
    return score


def _prune_buffer(buf: Deque[Tuple[float, str, float]], now_ts: float, window_sec: float) -> None:
    cutoff = now_ts - window_sec
    while buf and buf[0][0] < cutoff:
        buf.popleft()


def _fusion_aggregate(
    buf: Deque[Tuple[float, str, float]],
    *,
    writing_active: bool = False,
    sleeping_on_desk: bool = False,
    hand_raised: bool = False,
) -> Tuple[str, float, float]:
    return compute_window_attention_score(
        buf,
        writing_active=writing_active,
        sleeping_on_desk=sleeping_on_desk,
        hand_raised=hand_raised,
    )


def push_and_fuse(
    track_id: int,
    label: str,
    conf: float,
    now_ts: float,
    *,
    writing_active: bool = False,
    sleeping_on_desk: bool = False,
    hand_raised: bool = False,
) -> Dict[str, Any]:
    window_sec = float(getattr(Config, 'ATTENTION_CLS_FUSION_WINDOW_SEC', 3.0))
    max_samples = max(8, int(window_sec * 12))

    buf = _fusion_buffers.get(track_id)
    if buf is None or buf.maxlen != max_samples:
        buf = deque(maxlen=max_samples)
        _fusion_buffers[track_id] = buf

    buf.append((now_ts, label, conf))
    _prune_buffer(buf, now_ts, window_sec)

    stable_label, stable_score, avg_conf = _fusion_aggregate(
        buf,
        writing_active=writing_active,
        sleeping_on_desk=sleeping_on_desk,
        hand_raised=hand_raised,
    )
    return {
        'behavior_cls': stable_label,
        'behavior_cls_conf': avg_conf,
        'attention_score': stable_score,
        'state_type': CLASS_TO_STATE_TYPE.get(stable_label, 'looking_forward'),
        'posture_type': CLASS_TO_POSTURE.get(stable_label, 'sitting_upright'),
        'fusion_samples': len(buf),
        'fusion_window_sec': window_sec,
    }


def classify_track_roi(
    image_bgr: np.ndarray,
    track_id: int,
    face_bbox: Tuple[int, int, int, int],
    person_bbox: Optional[Tuple[int, int, int, int]],
    now_ts: float,
    *,
    writing_active: bool = False,
    sleeping_on_desk: bool = False,
    hand_raised: bool = False,
    high_load: bool = False,
    frame_no: int = 0,
) -> Optional[Dict[str, Any]]:
    """
    对单轨迹执行 ROI 分类并写入 3 秒融合缓冲。
    高负载时按 ATTENTION_CLS_FRAME_STRIDE 跳帧推理，融合仍使用历史样本。
    """
    if not is_enabled():
        return None

    stride = int(getattr(Config, 'ATTENTION_CLS_FRAME_STRIDE', 1))
    if high_load:
        stride = max(stride, int(getattr(Config, 'ATTENTION_CLS_FRAME_STRIDE_HIGH_LOAD', 3)))

    buf = _fusion_buffers.get(track_id)
    window_sec = float(getattr(Config, 'ATTENTION_CLS_FUSION_WINDOW_SEC', 3.0))

    should_infer = (frame_no % max(1, stride) == 0) or buf is None or len(buf) == 0

    ctx = dict(
        writing_active=writing_active,
        sleeping_on_desk=sleeping_on_desk,
        hand_raised=hand_raised,
    )

    if should_infer:
        use_person = bool(getattr(Config, 'ATTENTION_CLS_USE_PERSON_ROI', True))
        pb = person_bbox if use_person else None
        roi = crop_person_roi(image_bgr, face_bbox, pb)
        if roi is None:
            return None

        imgsz = int(getattr(Config, 'ATTENTION_CLS_IMGSZ', 384))
        if high_load:
            imgsz = min(imgsz, int(getattr(Config, 'ATTENTION_CLS_IMGSZ_HIGH_LOAD', 224)))

        label, conf, prob_map = _predict_roi(roi, imgsz=imgsz)
        fused = push_and_fuse(track_id, label, conf, now_ts, **ctx)
        fused['attention_source'] = 'classifier'
        fused['behavior_cls_probs'] = prob_map
        fused['behavior_cls_raw'] = label
        fused['behavior_cls_raw_conf'] = round(conf, 4)
        return fused

    if buf is None or len(buf) == 0:
        return None

    _prune_buffer(buf, now_ts, window_sec)
    stable_label, stable_score, avg_conf = _fusion_aggregate(buf, **ctx)
    return {
        'behavior_cls': stable_label,
        'behavior_cls_conf': avg_conf,
        'attention_score': stable_score,
        'state_type': CLASS_TO_STATE_TYPE.get(stable_label, 'looking_forward'),
        'posture_type': CLASS_TO_POSTURE.get(stable_label, 'sitting_upright'),
        'fusion_samples': len(buf),
        'fusion_window_sec': window_sec,
        'attention_source': 'classifier_cached',
    }


def prune_stale_fusion_buffers(now_ts: float, max_idle_sec: float = 8.0) -> None:
    stale = []
    for tid, buf in _fusion_buffers.items():
        if not buf or (now_ts - buf[-1][0]) > max_idle_sec:
            stale.append(tid)
    for tid in stale:
        _fusion_buffers.pop(tid, None)


def get_status() -> Dict[str, Any]:
    return {
        'enabled': bool(getattr(Config, 'ATTENTION_CLS_ENABLED', True)),
        'ready': _model_ready,
        'model_path': _model_path,
        'active_tracks': len(_fusion_buffers),
        'fusion_window_sec': float(getattr(Config, 'ATTENTION_CLS_FUSION_WINDOW_SEC', 3.0)),
    }
