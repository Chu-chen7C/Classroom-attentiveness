"""
课堂行为 YOLO 检测器（阶段 B）：笔/本/举手/低头/抬头/转头/睡觉/手机等。

权重路径：Config.BEHAVIOR_DET_MODEL_PATH 或 runs/detect/**/best.pt
数据集准备与训练见 scripts/train_classroom_behavior_detector.py
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from app.config import Config
from app.paths import backend_dir
from app.vision.geometry import iou

logger = logging.getLogger('ClassroomBehaviorDetect')

_init_lock = threading.Lock()
_model = None
_model_ready = False
_model_init_failed = False
_model_path: Optional[str] = None
_class_names: Dict[int, str] = {}

# 训练 data.yaml 中的 names 需与此一致（英文 slug）
DEFAULT_CLASS_NAMES = (
    'raise_head',
    'bow_head',
    'turn_head',
    'raise_hand',
    'book',
    'pen',
    'sleep',
    'phone',
)

# slug -> 监控融合标志
CLASS_TO_FLAGS: Dict[str, List[str]] = {
    'raise_head': ['headUpDetect'],
    'bow_head': ['headDownDetect'],
    'turn_head': ['turnHeadDetect', 'chatDetect'],
    'raise_hand': ['handRaiseDetect'],
    'book': ['bookNear'],
    'pen': ['penNear'],
    'sleep': ['sleepDetect'],
    'phone': ['phoneDetect'],
    'play_phone': ['phoneDetect'],
    'look_book': ['bookNear'],
}


def _discover_model_path() -> Optional[Path]:
    explicit = str(getattr(Config, 'BEHAVIOR_DET_MODEL_PATH', '') or '').strip()
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            p = Path(backend_dir()) / explicit
        if p.is_file():
            return p.resolve()

    root = Path(backend_dir())

    # 交付用固定权重：随仓库/交付包分发，避免「按修改时间取最新」选到劣质模型
    pinned = root / 'models' / 'behavior_det_best.pt'
    if pinned.is_file():
        return pinned.resolve()

    candidates: List[Path] = []
    for base in (
        root / 'runs' / 'detect' / 'classroom_behavior',
        root / 'runs' / 'detect' / 'runs',
        root / 'runs' / 'classroom_behavior_detect',
        root / 'models',
    ):
        if not base.exists():
            continue
        candidates.extend(base.rglob('best.pt'))

    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    logger.warning(
        '[BehaviorDet] 未找到固定权重 models/behavior_det_best.pt，'
        '回退到按修改时间选择（不保证最优）: %s', candidates[0]
    )
    return candidates[0].resolve()


def _init_model() -> bool:
    global _model, _model_ready, _model_path, _model_init_failed, _class_names
    if _model_ready and _model is not None:
        return True
    if not getattr(Config, 'BEHAVIOR_DET_ENABLED', True):
        return False

    with _init_lock:
        if _model_ready and _model is not None:
            return True
        explicit = str(getattr(Config, 'BEHAVIOR_DET_MODEL_PATH', '') or '').strip()
        if _model_init_failed and not explicit:
            return False
        if _model_init_failed and explicit:
            _model_init_failed = False
        path = _discover_model_path()
        if path is None:
            _model_init_failed = True
            logger.info(
                '[BehaviorDet] 未找到 best.pt，行为检测关闭（可训练后设置 BEHAVIOR_DET_MODEL_PATH）'
            )
            return False
        try:
            from ultralytics import YOLO
            _model = YOLO(str(path))
            _model_path = str(path)
            names = getattr(_model, 'names', {}) or {}
            _class_names = {int(k): str(v) for k, v in names.items()}
            _model_ready = True
            logger.info('[BehaviorDet] 已加载: %s (%d 类)', _model_path, len(_class_names))
            return True
        except Exception as e:
            _model_init_failed = True
            logger.warning('[BehaviorDet] 加载失败: %s', e)
            return False


def is_enabled() -> bool:
    if not getattr(Config, 'BEHAVIOR_DET_ENABLED', True):
        return False
    return _init_model()


def get_model_path() -> Optional[str]:
    _init_model()
    return _model_path


def get_status() -> Dict[str, Any]:
    return {
        'enabled': bool(getattr(Config, 'BEHAVIOR_DET_ENABLED', True)),
        'ready': _model_ready,
        'model_path': _model_path,
        'class_names': list(_class_names.values()) if _class_names else list(DEFAULT_CLASS_NAMES),
    }


def detect_frame(
    image_bgr: np.ndarray,
    *,
    high_load: bool = False,
) -> Dict[str, Any]:
    """全帧检测，返回 detections 列表。"""
    if not is_enabled() or _model is None:
        return {'ready': False, 'detections': []}

    imgsz = int(getattr(Config, 'BEHAVIOR_DET_IMGSZ', 960))
    if high_load:
        imgsz = min(imgsz, int(getattr(Config, 'BEHAVIOR_DET_IMGSZ_HIGH_LOAD', 640)))
    conf = float(getattr(Config, 'BEHAVIOR_DET_CONF', 0.35))
    iou = float(getattr(Config, 'BEHAVIOR_DET_IOU', 0.45))

    try:
        preds = _model.predict(
            source=image_bgr,
            imgsz=imgsz,
            conf=conf,
            iou=iou,
            verbose=False,
        )
        if not preds:
            return {'ready': True, 'detections': []}
        result = preds[0]
        boxes = result.boxes
        if boxes is None:
            return {'ready': True, 'detections': []}

        xyxy = boxes.xyxy.cpu().numpy()
        confs = boxes.conf.cpu().numpy()
        clses = boxes.cls.cpu().numpy().astype(int)

        detections: List[Dict[str, Any]] = []
        for i in range(len(xyxy)):
            x1, y1, x2, y2 = xyxy[i]
            w = max(0, int(x2 - x1))
            h = max(0, int(y2 - y1))
            if w <= 0 or h <= 0:
                continue
            cls_id = int(clses[i])
            slug = str(_class_names.get(cls_id, cls_id)).lower().replace(' ', '_')
            detections.append({
                'class_id': cls_id,
                'class': slug,
                'bbox': [int(x1), int(y1), w, h],
                'confidence': round(float(confs[i]), 4),
            })
        return {'ready': True, 'detections': detections}
    except Exception as e:
        logger.warning('[BehaviorDet] 推理失败: %s', e)
        return {'ready': bool(_model_ready), 'detections': []}


def _center_in_box(det_bbox: List[int], person_bbox: Tuple[int, int, int, int]) -> bool:
    dx, dy, dw, dh = det_bbox
    px, py, pw, ph = person_bbox
    cx = dx + dw / 2.0
    cy = dy + dh / 2.0
    return px <= cx <= px + pw and py <= cy <= py + ph


def match_detections_to_person(
    person_bbox: Optional[Tuple[int, int, int, int]],
    detections: List[Dict[str, Any]],
    *,
    face_bbox: Optional[Tuple[int, int, int, int]] = None,
) -> Dict[str, Any]:
    """
    将全帧检测结果关联到单个人体框，输出融合用标志与原始命中列表。
    """
    flags: Dict[str, Any] = {
        'headUpDetect': False,
        'headDownDetect': False,
        'turnHeadDetect': False,
        'chatDetect': False,
        'handRaiseDetect': False,
        'bookNear': False,
        'penNear': False,
        'sleepDetect': False,
        'phoneDetect': False,
        'matched': [],
        'hand_raise_score': 0.0,
    }
    if person_bbox is None or not detections:
        return flags

    min_iou = float(getattr(Config, 'BEHAVIOR_DET_PERSON_MATCH_MIN_IOU', 0.08))
    conf_thr = float(getattr(Config, 'BEHAVIOR_DET_CONF', 0.35))
    bow_head_conf_thr = float(getattr(Config, 'BEHAVIOR_DET_BOW_HEAD_CONF', 0.5))

    matched: List[Dict[str, Any]] = []
    for det in detections:
        slug = str(det.get('class', '')).lower()
        det_conf = float(det.get('confidence', 0))
        # 低头类误报率高，需更高置信度才采信；其余类别沿用通用阈值
        min_conf = bow_head_conf_thr if slug == 'bow_head' else conf_thr
        if det_conf < min_conf:
            continue
        db = det.get('bbox')
        if not db or len(db) < 4:
            continue
        db_tuple = tuple(map(int, db))
        overlap = iou(db_tuple, person_bbox)
        center_ok = _center_in_box(db, person_bbox)
        if overlap < min_iou and not center_ok:
            continue
        matched.append(det)
        for flag_key in CLASS_TO_FLAGS.get(slug, []):
            flags[flag_key] = True

    # 举手：检测框 + 与脸框上缘关系
    if flags['handRaiseDetect']:
        flags['hand_raise_score'] = max(flags['hand_raise_score'], 0.75)
    elif face_bbox is not None:
        for det in matched:
            if det.get('class') == 'raise_hand':
                fx, fy, fw, fh = face_bbox
                dx, dy, dw, dh = det['bbox']
                if dy + dh < fy + fh * 0.5:
                    flags['hand_raise_score'] = max(flags['hand_raise_score'], 0.55)

    return {**flags, 'matched': matched}


def merge_into_pose_flags(
    pose_flags: Optional[Dict[str, Any]],
    det_flags: Dict[str, Any],
) -> Dict[str, Any]:
    """几何 pose_flags 与检测器结果融合。"""
    out = dict(pose_flags or {})
    if det_flags.get('handRaiseDetect'):
        out['handRaised'] = True
        out['handRaiseDetect'] = True
    if det_flags.get('headDownDetect'):
        out['headDownDetect'] = True
        if out.get('poseReliable'):
            out['headDownPose'] = True
    if det_flags.get('headUpDetect'):
        out['headUpPose'] = True
    if det_flags.get('turnHeadDetect'):
        out['turningHeadPose'] = True
    out['behaviorDetect'] = {
        'bookNear': bool(det_flags.get('bookNear')),
        'penNear': bool(det_flags.get('penNear')),
        'sleepDetect': bool(det_flags.get('sleepDetect')),
        'phoneDetect': bool(det_flags.get('phoneDetect')),
        'hand_raise_score': float(det_flags.get('hand_raise_score', 0.0)),
    }
    return out
