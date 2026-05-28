from typing import Optional

import cv2
import numpy as np
import time
import logging
import os
import json
import threading
from collections import deque
from app.config import Config
from app.services.attention_scoring import (
    apply_eye_status_adjustment,
    attention_level_from_score,
    expression_type_from_eye_status,
    finalize_attention,
)
from app.paths import project_root, backend_dir
from app.vision.camera_read import decode_payload_bgr
from app.vision.frame_quality import assess_monitor_frame, validate_face_detection
from app.vision.geometry import iou, stabilize_face_boxes
from app.vision.head_pose import analyze_attention_state
from app.vision.head_angles import estimate_head_pose_degrees
from app.vision.head_orientation import (
    harmonize_monitor_output,
    reconcile_head_state,
    is_head_down_evidence,
    resolve_side_state_from_yaw,
    infer_head_down_from_face_geometry,
)
from app.vision.track_stabilizer import (
    assign_tracks_exclusive,
    stabilize_behavior_label,
    stabilize_head_state_mode,
    face_center_inside_person,
)
from app.vision.behavior_timers import update_behavior_timers, prune_stale_timers
from app.vision.writing_state import evaluate_writing_frame, confirm_writing
from app.vision.behavior_evidence import (
    apply_pose_first_head_down_gate,
    chat_side_frame_evidence,
    classifier_blend_weight,
    hand_raise_frame_evidence,
    head_down_timer_evidence,
    phone_near_person,
    resolve_chat_state_from_evidence,
)
from app.services.attention_breakdown import build_score_breakdown, resolve_primary_reason
from app.services import attention_classifier_service as _attn_cls
from app.services import classroom_behavior_detect_service as _beh_det

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger('FaceService')
_DEBUG_LOG_PATH = os.path.join(
    os.path.abspath(os.path.join(project_root(), '..')),
    'debug-bafe9a.log',
)

# 线程锁保护模型初始化
_init_lock = threading.Lock()
_state_lock = threading.Lock()  # 保护全局可变状态

_cascade_face = None
_cascade_eye = None
_cascade_profile = None
_init_status = False

# 受 _state_lock 保护的全局状态
_track_state = {
    'last_ts': 0.0,
    'last_box': None,   # (x, y, w, h)
    'last_boxes': [],
    'last_count': 0,
}
_state_tracker = {
    'next_id': 1,
    'tracks': {},
}
_monitor_identity = {
    'session_key': None,
    'started_ts': 0.0,
}
_classroom_stats_window = {
    'samples': [],
    'window_sec': float(getattr(Config, 'VISION_CLASSROOM_STATS_WINDOW_SEC', 5.0)),
}
_pose_model = None
_pose_ready = False
_pose_model_path: Optional[str] = None
_embedding_service = None
_embedding_ready = False
_yunet_frame_cache = None
_yunet_frame_cache_key = None
_student_reid_bank = {}
_student_spatial_anchor = {}
_monitor_spatial_identity = {}
_dnn_face_net = None
_dnn_ready = False
_system_load_cache = {
    'cpu': 0.0,
    'memory': 0.0,
    'ts': 0.0,
    'interval_sec': 2.0,
}

# 方案 A：人体框 + 姿态关键点统一由 YOLO11n-pose 承担（见 VISION_POSE_MODEL）
DEFAULT_POSE_WEIGHT = 'yolo11n-pose.pt'

# 必需模型文件列表（初始化时必须存在）
REQUIRED_MODELS = []  # 根据实际需求配置，空列表表示不强制检查


def _validate_model_files():
    """验证必需模型文件是否存在"""
    missing = []
    for name, path in REQUIRED_MODELS:
        if not os.path.exists(path):
            missing.append(f"{name}: {path}")
    if missing:
        raise FileNotFoundError(f"缺少必需模型文件:\n" + "\n".join(missing))
_calibration = {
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
_calibration_profiles = {
    # 3-6m: close classroom camera (front row emphasis)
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
    # 6-15m: standard classroom view (recommended default)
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
    # 15m+ (long distance): stronger anti-false-match constraints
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


def _debug_log(message, data, hypothesis_id, run_id='pre-fix'):
    # region agent log
    try:
        payload = {
            'sessionId': 'bafe9a',
            'runId': run_id,
            'hypothesisId': hypothesis_id,
            'location': 'backend/app/services/face_service.py',
            'message': message,
            'data': data,
            'timestamp': int(time.time() * 1000),
        }
        with open(_DEBUG_LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(json.dumps(payload, ensure_ascii=False) + '\n')
    except Exception:
        pass
    # endregion


def _normalize_vector(vec):
    arr = np.array(vec, dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-8:
        return arr.tolist()
    return (arr / norm).tolist()


def _use_sface_pipeline():
    if not bool(getattr(Config, 'FACE_USE_SFACE', True)):
        return False
    svc = _get_embedding_service()
    return bool(svc and svc.has_recognizer())


def _get_embedding_service():
    global _embedding_service, _embedding_ready
    if _embedding_service is not None:
        return _embedding_service
    with _init_lock:
        if _embedding_service is not None:
            return _embedding_service
        try:
            from app.services.face_embedding_service import get_face_embedding_service
            _embedding_service = get_face_embedding_service()
            _embedding_ready = bool(_embedding_service.is_ready())
            if _embedding_ready:
                logger.info("[FaceService] YuNet + SFace 深度特征链路已启用")
            else:
                logger.warning(
                    "[FaceService] YuNet/SFace 未就绪，将回退 LBP 特征；"
                    "请运行 backend/scripts/download_models.py"
                )
        except Exception as e:
            logger.warning("[FaceService] 无法加载 FaceEmbeddingService: %s", e)
            _embedding_service = None
            _embedding_ready = False
    return _embedding_service


def _yunet_conf_threshold():
    return float(getattr(Config, 'VISION_YUNET_FACE_CONF', 0.45))


def _clear_yunet_frame_cache():
    global _yunet_frame_cache, _yunet_frame_cache_key
    _yunet_frame_cache = None
    _yunet_frame_cache_key = None


def reset_monitor_identity_state(session_key=None):
    """新开监控会话时清空轨迹身份状态，避免沿用上次的投票/缓存。"""
    global _monitor_identity, _monitor_spatial_identity
    _monitor_spatial_identity.clear()
    with _state_lock:
        _state_tracker['tracks'] = {}
        _state_tracker['next_id'] = 1
        if hasattr(process_frame_for_monitoring, 'frame_no'):
            process_frame_for_monitoring.frame_no = 0
        _monitor_identity['session_key'] = session_key
        _monitor_identity['started_ts'] = time.perf_counter()
    _clear_yunet_frame_cache()
    try:
        _get_embedding_service()
    except Exception:
        pass
    logger.info("[Monitor] identity state reset session=%s", session_key)


def _ensure_monitor_session(session_key=None):
    key = str(session_key) if session_key is not None else None
    if key and key != _monitor_identity.get('session_key'):
        reset_monitor_identity_state(key)
    elif _monitor_identity.get('started_ts', 0.0) <= 0:
        _monitor_identity['started_ts'] = time.perf_counter()


def _in_fast_identity_bootstrap(now_ts=None):
    started = float(_monitor_identity.get('started_ts', 0.0))
    if started <= 0:
        return False
    if now_ts is None:
        now_ts = time.perf_counter()
    window = float(getattr(Config, 'FACE_MONITOR_FAST_BOOTSTRAP_SEC', 3.0))
    return (now_ts - started) <= window


def _yunet_detections_for_frame(image_bgr):
    """同一监控帧内复用 YuNet 检测结果，避免每张脸重复推理。"""
    global _yunet_frame_cache, _yunet_frame_cache_key
    if image_bgr is None or image_bgr.size == 0:
        return []
    svc = _get_embedding_service()
    if svc is None or not svc.is_ready():
        return []
    cache_key = (image_bgr.shape[0], image_bgr.shape[1], id(image_bgr))
    if _yunet_frame_cache_key == cache_key and _yunet_frame_cache is not None:
        return _yunet_frame_cache
    dets = svc.detect_faces_with_rows(image_bgr, conf_threshold=_yunet_conf_threshold())
    _yunet_frame_cache_key = cache_key
    _yunet_frame_cache = dets
    return dets


def _sface_extract_for_bbox(image_bgr, face_bbox):
    """在整帧图像上匹配 YuNet 框并提取 SFace 特征。"""
    svc = _get_embedding_service()
    if svc is None or not svc.is_ready() or image_bgr is None:
        return None

    x, y, w, h = map(int, face_bbox)
    min_iou = float(getattr(Config, 'FACE_YUNET_MATCH_MIN_IOU', 0.22))
    best_det = None
    best_iou = 0.0
    for det in _yunet_detections_for_frame(image_bgr):
        db = det['bbox']
        ov = iou((x, y, w, h), db)
        if ov > best_iou:
            best_iou = ov
            best_det = det

    if best_det is not None and best_iou >= min_iou:
        return svc.process_face_from_row(image_bgr, best_det)
    return svc.process_face(image_bgr, (x, y, w, h), landmarks=None)


def _dedupe_enrollment_face_boxes(boxes, iou_thr=0.42):
    ordered = sorted(boxes, key=lambda b: b[2] * b[3], reverse=True)
    kept = []
    for box in ordered:
        if all(iou(box, prev) < iou_thr for prev in kept):
            kept.append(box)
    return kept


def _collect_enrollment_face_boxes(image_bgr):
    """录入专用：多策略检测，返回去重后的全部人脸框。"""
    if image_bgr is None or image_bgr.size == 0:
        return []

    work = image_bgr
    h, w = image_bgr.shape[:2]
    scale = 1.0
    max_side = max(h, w)
    if max_side > 1280:
        scale = 1280.0 / max_side
        work = cv2.resize(image_bgr, (int(w * scale), int(h * scale)))

    def _to_orig(box):
        x, y, bw, bh = map(int, box)
        if scale != 1.0:
            inv = 1.0 / scale
            x, y, bw, bh = int(x * inv), int(y * inv), int(bw * inv), int(bh * inv)
        return (x, y, bw, bh)

    candidates = []

    svc = _get_embedding_service()
    if svc is not None and svc.has_detector():
        for thr in (0.22, 0.30, 0.40, 0.50):
            for det in svc.detect_faces_with_rows(work, conf_threshold=thr):
                candidates.append(_to_orig(det['bbox']))
            if candidates:
                break

    if not candidates:
        try:
            _init_dnn_face_detector()
        except Exception:
            pass
        if _dnn_ready:
            for thr in (0.45, 0.55, 0.65):
                for box in _detect_faces_dnn(work, conf_threshold=thr):
                    candidates.append(_to_orig(box))
                if candidates:
                    break

    if not candidates and _init_cascades():
        gray = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY)
        enhanced = _adaptive_preprocess(gray)
        for scale_factor, min_neighbors, min_size in (
            (1.05, 3, (24, 24)),
            (1.08, 4, (28, 28)),
            (1.12, 5, (32, 32)),
            (1.18, 4, (40, 40)),
        ):
            raw = _cascade_face.detectMultiScale(
                enhanced,
                scaleFactor=scale_factor,
                minNeighbors=min_neighbors,
                minSize=min_size,
                flags=cv2.CASCADE_SCALE_IMAGE,
            )
            if len(raw) > 0:
                for b in raw:
                    candidates.append(_to_orig(tuple(map(int, b))))
                break

    return _dedupe_enrollment_face_boxes(candidates)


def _pick_best_enrollment_face_box(image_bgr, candidates):
    """在多人候选框中按 SFace 质量选最佳，而非单纯选最大框。"""
    if not candidates:
        return None
    if _use_sface_pipeline():
        best_box = None
        best_score = -1.0
        for box in candidates:
            meta = _enrollment_extract_sface(image_bgr, box)
            if meta is None or not meta.get('features'):
                continue
            q = meta.get('quality') or {}
            score = float(q.get('score', 0.0) if isinstance(q, dict) else 0.0)
            if score > best_score:
                best_score = score
                best_box = box
        if best_box is not None:
            return best_box
    return max(candidates, key=lambda b: b[2] * b[3])


def _detect_faces_enrollment_robust(image_bgr):
    """
    录入专用：多策略检测人脸（YuNet 多阈值 / DNN / Haar 多尺度），适配大图与户外照片。
    返回 (x, y, w, h) 或 None。
    """
    candidates = _collect_enrollment_face_boxes(image_bgr)
    if not candidates:
        return None
    return _pick_best_enrollment_face_box(image_bgr, candidates)


def _enrollment_extract_sface(image_bgr, face_bbox):
    """在已知人脸框上提取 SFace 特征（录入）。"""
    svc = _get_embedding_service()
    if svc is None or not svc.has_recognizer() or face_bbox is None:
        return None
    x, y, w, h = map(int, face_bbox)
    result = svc.process_face(image_bgr, (x, y, w, h), landmarks=None)
    if result is None or not result.embedding:
        return None
    q = svc.quality_to_dict(result.quality)
    if not q.get('ok') and float(q.get('score', 0)) >= 0.25:
        q['ok'] = True
        q['reason'] = 'enroll_relaxed'
    return {
        'ok': q.get('ok', False),
        'features': result.embedding,
        'quality': q,
        'faceBox': [x, y, w, h],
        'method': 'yunet_sface',
    }


def _sface_extract_from_image_data(image_data: str):
    image = decode_payload_bgr(image_data)
    if image is None:
        return None, None
    svc = _get_embedding_service()
    if svc is None or not svc.has_recognizer():
        return None, image

    enroll_boxes = _collect_enrollment_face_boxes(image)
    if len(enroll_boxes) > 1:
        return None, image

    enroll_thr = float(getattr(Config, 'FACE_ENROLL_YUNET_CONF', 0.35))
    result = svc.extract_best_from_image(image, conf_threshold=enroll_thr)
    if result is not None:
        return result, image

    face_bbox = _pick_best_enrollment_face_box(image, enroll_boxes)
    if face_bbox is None:
        return None, image

    meta = _enrollment_extract_sface(image, face_bbox)
    if meta is None:
        return None, image

    class _Wrap:
        pass

    w = _Wrap()
    w.embedding = meta['features']
    w.quality = type('Q', (), {
        'is_good_quality': meta['quality'].get('ok', True),
        'score': meta['quality'].get('score', 0.5),
        'reason': meta['quality'].get('reason', 'ok'),
        'blur_score': meta['quality'].get('blur', 0),
        'brightness_score': meta['quality'].get('brightness', 0),
        'contrast_score': meta['quality'].get('contrast', 0),
        'pose_score': meta['quality'].get('pose', 0),
        'size_score': meta['quality'].get('size', 0),
    })()
    w.face_box = tuple(meta['faceBox'])
    return w, image


def _auto_gamma(gray):
    mean_val = float(np.mean(gray))
    if mean_val <= 1e-6:
        return gray
    gamma = float(np.clip(np.log(128.0 / mean_val), 0.3, 3.0))
    if abs(gamma - 1.0) < 0.08:
        return gray
    inv_gamma = 1.0 / gamma
    lut = np.array([((i / 255.0) ** inv_gamma) * 255 for i in range(256)], dtype=np.uint8)
    return cv2.LUT(gray, lut)


def _adaptive_preprocess(gray):
    if gray is None or gray.size == 0:
        return gray
    mean_val = float(np.mean(gray))
    std_val = float(np.std(gray))
    if mean_val < 60:
        gray = _auto_gamma(gray)
    elif mean_val > 200:
        gray = _auto_gamma(gray)
    clip_limit = 2.0
    if std_val < 35:
        clip_limit = 3.5
    elif std_val < 50:
        clip_limit = 2.8
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=(8, 8))
    gray = clahe.apply(gray)
    return gray


def _resample_vector(vec, target_dim):
    if target_dim <= 0:
        return []
    arr = np.array(vec, dtype=np.float32).flatten()
    if arr.size == 0:
        return [0.0] * target_dim
    if arr.size == target_dim:
        return arr.tolist()
    src_x = np.linspace(0.0, 1.0, num=arr.size)
    dst_x = np.linspace(0.0, 1.0, num=target_dim)
    out = np.interp(dst_x, src_x, arr)
    return out.tolist()


def _extract_identity_context_feature(image_bgr, face_bbox, target_dim):
    if image_bgr is None or target_dim <= 0 or face_bbox is None:
        return [0.0] * target_dim
    ih, iw = image_bgr.shape[:2]
    x, y, w, h = map(int, face_bbox)
    # Approximate upper-body ROI under face to improve identity robustness when face is partially occluded.
    x1 = max(0, x - int(0.45 * w))
    x2 = min(iw, x + int(1.45 * w))
    y1 = min(ih - 1, y + int(0.55 * h))
    y2 = min(ih, y + int(3.0 * h))
    if x2 <= x1 or y2 <= y1:
        return [0.0] * target_dim

    roi = image_bgr[y1:y2, x1:x2]
    if roi.size == 0:
        return [0.0] * target_dim
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    h_hist = cv2.calcHist([hsv], [0], None, [16], [0, 180]).flatten()
    s_hist = cv2.calcHist([hsv], [1], None, [8], [0, 256]).flatten()
    v_hist = cv2.calcHist([hsv], [2], None, [8], [0, 256]).flatten()
    raw = np.concatenate([h_hist, s_hist, v_hist]).astype(np.float32)
    raw_sum = float(raw.sum())
    if raw_sum > 0:
        raw = raw / raw_sum
    ctx = _resample_vector(raw, target_dim)
    return _normalize_vector(ctx)


def _evaluate_face_roi_quality(face_gray, image_shape, face_bbox):
    if face_gray is None or face_gray.size == 0:
        return {'ok': False, 'score': 0.0, 'reason': 'empty_face'}
    ih, iw = image_shape[:2]
    x, y, w, h = map(int, face_bbox)
    blur_val = float(cv2.Laplacian(face_gray, cv2.CV_64F).var())
    mean_light = float(np.mean(face_gray))
    area_ratio = float((w * h) / max(1.0, ih * iw))
    # Weighted quality score.
    blur_score = min(1.0, blur_val / 180.0)
    light_score = max(0.0, 1.0 - abs(mean_light - 130.0) / 110.0)
    area_score = min(1.0, area_ratio / 0.02)  # face should take at least ~2% of frame for stable enroll
    quality = 0.45 * blur_score + 0.25 * light_score + 0.30 * area_score
    ok = blur_val >= 55.0 and area_ratio >= 0.004 and (45.0 <= mean_light <= 225.0)
    reason = 'ok' if ok else f'blur={blur_val:.1f},light={mean_light:.1f},area={area_ratio:.4f}'
    return {'ok': ok, 'score': round(float(quality), 4), 'reason': reason}


def _face_boxes_are_spatially_separated(boxes, min_gap_factor=1.12):
    """判断多个框是否对应不同位置的人（而非同一人重复检测）。"""
    if len(boxes) < 2:
        return False
    from app.vision.geometry import horizontal_overlap_ratio, same_person_face_duplicate

    centers = [_center(b) for b in boxes]
    sizes = [max(float(b[2]), float(b[3])) for b in boxes]
    avg_size = sum(sizes) / max(1, len(sizes))
    max_dist = 0.0
    max_pair = (0, 1)
    for i in range(len(centers)):
        for j in range(i + 1, len(centers)):
            d = ((centers[i][0] - centers[j][0]) ** 2 + (centers[i][1] - centers[j][1]) ** 2) ** 0.5
            if d > max_dist:
                max_dist = d
                max_pair = (i, j)
    if max_dist < avg_size * min_gap_factor:
        return False
    i, j = max_pair
    if same_person_face_duplicate(boxes[i], boxes[j]):
        return False
    dx = abs(centers[i][0] - centers[j][0])
    horiz_ov = horizontal_overlap_ratio(boxes[i], boxes[j])
    # 课堂前排：真实两人通常水平拉开；高重叠且水平距离小 → 低头重复框
    if horiz_ov >= 0.38 and dx < avg_size * 0.50:
        return False
    return True


def _apply_temporal_single_person_stabilization(boxes):
    """
    课堂场景时序稳定化：
    - 空间分离的多人脸优先全部保留（多人监测）
    - 仅在单人场景下合并重复误检框
    - 对单人框做轻量平滑，降低跳变
    """
    now = time.perf_counter()

    with _state_lock:
        last_box = _track_state['last_box']
        last_boxes = _track_state.get('last_boxes', [])
        last_count = _track_state['last_count']
        last_ts = _track_state['last_ts']

        if not boxes:
            hold_window_sec = _calibration.get('hold_window_sec', 1.05)
            if last_count >= 2:
                hold_window_sec = max(hold_window_sec, 1.8)
            if last_boxes and (now - last_ts) <= hold_window_sec:
                _track_state['last_ts'] = now
                _track_state['last_count'] = len(last_boxes)
                _track_state['last_box'] = last_boxes[0] if len(last_boxes) == 1 else None
                _track_state['last_boxes'] = last_boxes[:]
                return last_boxes[:]

            _track_state['last_ts'] = now
            _track_state['last_count'] = 0
            _track_state['last_box'] = None
            _track_state['last_boxes'] = []
            return boxes

        recent_window = _calibration.get('recent_window_sec', 1.2)
        recent = (now - last_ts) < recent_window and (last_box is not None or last_count >= 2)

        max_faces = int(getattr(Config, 'VISION_MAX_FACES_PER_FRAME', 8))
        classroom_gap = 0.90
        selected = boxes[:max_faces]
        collapse_branch = 'none'

        spatially_separated = (
            len(boxes) >= 2
            and _face_boxes_are_spatially_separated(boxes, min_gap_factor=classroom_gap)
        )

        multi_person_hold = float(_track_state.get('multi_person_hold_until', 0.0))
        if spatially_separated:
            _track_state['multi_person_hold_until'] = now + 10.0
            multi_person_hold = _track_state['multi_person_hold_until']
            selected = boxes[:max_faces]
            collapse_branch = 'multi_person_all'
        elif len(boxes) >= 2:
            from app.vision.geometry import collapse_same_person_face_boxes

            deduped = collapse_same_person_face_boxes(boxes)
            if len(deduped) == 1:
                selected = deduped
                collapse_branch = 'same_person_dedupe'
            elif _face_boxes_are_spatially_separated(deduped, min_gap_factor=classroom_gap):
                _track_state['multi_person_hold_until'] = now + 10.0
                multi_person_hold = _track_state['multi_person_hold_until']
                selected = deduped[:max_faces]
                collapse_branch = 'multi_person_all'
            elif last_count <= 1 and last_box is not None:
                lcx = last_box[0] + last_box[2] / 2.0
                lcy = last_box[1] + last_box[3] / 2.0

                def _near_last(b):
                    cx = b[0] + b[2] / 2.0
                    cy = b[1] + b[3] / 2.0
                    return ((cx - lcx) ** 2 + (cy - lcy) ** 2) ** 0.5

                selected = [min(deduped, key=_near_last)]
                collapse_branch = 'single_person_pick_nearest'
            else:
                selected = [max(deduped, key=lambda b: b[2] * b[3])]
                collapse_branch = 'single_person_pick_largest'

        if not spatially_separated and recent and last_count > 0 and len(boxes) > (last_count + 2):
            def min_dist_to_last(b):
                cx = b[0] + b[2] / 2.0
                cy = b[1] + b[3] / 2.0
                if not last_boxes:
                    return 0.0
                dists = []
                for lb in last_boxes:
                    lcx = lb[0] + lb[2] / 2.0
                    lcy = lb[1] + lb[3] / 2.0
                    dists.append(((cx - lcx) ** 2 + (cy - lcy) ** 2) ** 0.5)
                return min(dists)

            keep_n = min(len(boxes), max(last_count + 1, 2), max_faces)
            selected = sorted(boxes, key=min_dist_to_last)[:keep_n]
            collapse_branch = 'trim_spike'

        if (
            not spatially_separated
            and recent
            and last_count == 1
            and len(selected) > 1
            and now >= multi_person_hold
            and not _face_boxes_are_spatially_separated(selected, min_gap_factor=classroom_gap)
        ):
            lcx = last_box[0] + last_box[2] / 2.0
            lcy = last_box[1] + last_box[3] / 2.0

            def score(b):
                cx = b[0] + b[2] / 2.0
                cy = b[1] + b[3] / 2.0
                center_dist = ((cx - lcx) ** 2 + (cy - lcy) ** 2) ** 0.5
                area_ratio = abs((b[2] * b[3]) - (last_box[2] * last_box[3])) / max(1.0, (last_box[2] * last_box[3]))
                return center_dist + area_ratio * 80.0

            best = min(boxes, key=score)
            selected = [best]
            collapse_branch = 'single_person_collapse'
        elif last_count >= 2 and len(selected) >= 2:
            collapse_branch = 'multi_person_maintained'

        smooth_alpha = _calibration.get('smooth_alpha', 0.65)
        if len(selected) == 1 and recent and last_box is not None and last_count <= 1:
            cx = int(round(last_box[0] * (1 - smooth_alpha) + selected[0][0] * smooth_alpha))
            cy = int(round(last_box[1] * (1 - smooth_alpha) + selected[0][1] * smooth_alpha))
            cw = int(round(last_box[2] * (1 - smooth_alpha) + selected[0][2] * smooth_alpha))
            ch = int(round(last_box[3] * (1 - smooth_alpha) + selected[0][3] * smooth_alpha))
            selected = [(cx, cy, cw, ch)]

        _track_state['last_ts'] = now
        _track_state['last_count'] = len(selected)
        _track_state['last_box'] = selected[0] if len(selected) == 1 else None
        _track_state['last_boxes'] = selected[:]
        # region agent log
        if len(boxes) != len(selected) or collapse_branch != 'none':
            _debug_log('temporal_face_stabilization', {
                'inputBoxCount': len(boxes),
                'outputBoxCount': len(selected),
                'lastCount': int(last_count),
                'recent': bool(recent),
                'collapseBranch': collapse_branch,
            }, 'H-A')
        # endregion
        return selected


def _center(box):
    x, y, w, h = box
    return (x + w / 2.0, y + h / 2.0)


def _face_boxes_are_separated(boxes, min_gap_factor=1.12):
    """判断多个框是否属于不同位置的独立人脸（而非同一人重复检测）。"""
    if len(boxes) < 2:
        return False
    centers = [_center(b) for b in boxes]
    sizes = [max(float(b[2]), float(b[3])) for b in boxes]
    avg_size = sum(sizes) / max(1, len(sizes))
    max_dist = 0.0
    for i in range(len(centers)):
        for j in range(i + 1, len(centers)):
            d = ((centers[i][0] - centers[j][0]) ** 2 + (centers[i][1] - centers[j][1]) ** 2) ** 0.5
            max_dist = max(max_dist, d)
    return max_dist >= avg_size * min_gap_factor


def _student_id_str(student):
    if not student:
        return ''
    return str(student.get('id', '') or '')


def _spatial_monitor_cell(bbox, image_shape, grid_w=12, grid_h=8):
    ih, iw = image_shape[:2]
    x, y, w, h = map(float, bbox)
    cx = (x + w / 2.0) / max(1.0, float(iw))
    cy = (y + h / 2.0) / max(1.0, float(ih))
    gx = int(min(grid_w - 1, max(0, cx * grid_w)))
    gy = int(min(grid_h - 1, max(0, cy * grid_h)))
    return gx, gy


def _spatial_monitor_keys(bbox, image_shape, grid_w=12, grid_h=8):
    gx, gy = _spatial_monitor_cell(bbox, image_shape, grid_w=grid_w, grid_h=grid_h)
    keys = set()
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            keys.add((gx + dx, gy + dy))
    return keys


def _lookup_spatial_identity(bbox, image_shape, now_ts, exclude_student_ids=None):
    hold_sec = float(_calibration.get('spatial_identity_hold_sec', 45.0))
    exclude_student_ids = exclude_student_ids or set()
    best = None
    for key in _spatial_monitor_keys(bbox, image_shape):
        entry = _monitor_spatial_identity.get(key)
        if not entry:
            continue
        if (now_ts - float(entry.get('ts', 0.0))) > hold_sec:
            continue
        sid = _student_id_str(entry.get('student'))
        if sid and sid in exclude_student_ids:
            continue
        if best is None or float(entry.get('confidence', 0.0)) > float(best.get('confidence', 0.0)):
            best = entry
    if best is None:
        return None, 0.0
    return best.get('student'), float(best.get('confidence', 0.0))


def _update_spatial_identity(bbox, image_shape, student, confidence, now_ts):
    if not student:
        return
    payload = {
        'student': student,
        'confidence': float(confidence),
        'ts': now_ts,
    }
    key = _spatial_monitor_cell(bbox, image_shape)
    old = _monitor_spatial_identity.get(key)
    if old is None or float(payload['confidence']) >= float(old.get('confidence', 0.0)) * 0.85:
        _monitor_spatial_identity[key] = dict(payload)


def _bootstrap_track_identity(
    tr,
    bbox,
    image_shape,
    now_ts,
    exclude_student_ids=None,
    *,
    multi_face_scene: bool = False,
):
    if tr is None or image_shape is None:
        return False
    if multi_face_scene and bool(getattr(Config, 'MONITOR_DISABLE_SPATIAL_BOOTSTRAP_MULTI', True)):
        return False
    if tr.get('identity_cache') is not None:
        return False
    state = tr.get('identity_state') or {}
    if state.get('confirmed') is not None:
        return False
    slot_student, slot_conf = _lookup_spatial_identity(
        bbox, image_shape, now_ts, exclude_student_ids=exclude_student_ids,
    )
    if slot_student is None:
        return False
    tr['identity_cache'] = {
        'student': slot_student,
        'ts': now_ts,
        'distance': None,
        'confidence': max(0.12, slot_conf),
    }
    tr['identity_state'] = {
        'confirmed': slot_student,
        'confirmed_ts': now_ts,
        'votes': {str(slot_student.get('id', '')): 4},
    }
    # region agent log
    _debug_log('monitor_spatial_identity_bootstrap', {
        'trackId': tr.get('track_id'),
        'studentName': slot_student.get('name'),
        'slotConfidence': round(float(slot_conf), 4),
    }, 'H-F')
    # endregion
    return True


def _empty_monitor_result(
    *,
    elapsed_ms: float = 0.0,
    frame_quality: Optional[dict] = None,
    high_load: bool = False,
) -> dict:
    fq = frame_quality or {}
    return {
        'faces': [],
        'totalFaces': 0,
        'avgAttentionScore': 0,
        'highAttentionRate': 0,
        'mediumAttentionRate': 0,
        'lowAttentionRate': 0,
        'headDownRate': 0.0,
        'headUpRate': 0.0,
        'eyesClosedRate': 0.0,
        'turningHeadRate': 0.0,
        'processingTimeMs': round(elapsed_ms, 1),
        'fpsOptimization': 'high_load' if high_load else 'normal',
        'skippedFrame': False,
        'frameQuality': fq,
        'cameraOccluded': not fq.get('acceptable', True),
        'attentionClassifier': _attn_cls.get_status(),
        'behaviorDetector': _beh_det.get_status(),
    }


def _dedupe_face_candidates(candidates: list) -> list:
    """按 IoU 合并重复检测框，保留 YuNet 分数更高者。"""
    if len(candidates) < 2:
        return candidates
    ordered = sorted(
        candidates,
        key=lambda c: float(c.get('yunet_confidence') or 0.0),
        reverse=True,
    )
    kept: list = []
    for cand in ordered:
        box = (cand['x'], cand['y'], cand['width'], cand['height'])
        if any(iou(box, (k['x'], k['y'], k['width'], k['height'])) >= 0.45 for k in kept):
            continue
        kept.append(cand)
    return kept


def _collect_monitor_face_boxes(image_bgr, *, high_load: bool = False):
    """多阈值 YuNet + 级联/DNN 补充，提高课堂远景检出率。"""
    out: list = []

    def _push(x, y, w, h, yunet_conf, has_lm):
        out.append({
            'x': int(x),
            'y': int(y),
            'width': int(w),
            'height': int(h),
            'yunet_confidence': yunet_conf,
            'has_landmarks': bool(has_lm),
        })

    svc = _get_embedding_service()
    if _use_sface_pipeline() and svc is not None and svc.is_ready():
        base_thr = float(getattr(Config, 'VISION_YUNET_FACE_CONF', 0.45))
        thresholds = [base_thr, max(0.32, base_thr - 0.08), max(0.28, base_thr - 0.12)]
        if high_load:
            thresholds = thresholds[:2]
        for thr in thresholds:
            for det in svc.detect_faces_with_rows(image_bgr, conf_threshold=thr):
                x, y, wb, hb = det['bbox']
                _push(x, y, wb, hb, float(det.get('confidence', 0.0)), bool(det.get('landmarks')))
            if out:
                break

    robust = _detect_faces_robust(image_bgr)
    for (x, y, w, h) in robust:
        box = (int(x), int(y), int(w), int(h))
        if any(
            iou(box, (c['x'], c['y'], c['width'], c['height'])) >= 0.35
            for c in out
        ):
            continue
        _push(x, y, w, h, None, False)

    return _dedupe_face_candidates(out)


def _match_candidate_meta(face_candidates: list, bbox: tuple) -> Optional[dict]:
    """稳定化后框与 YuNet 元数据按 IoU 对齐（坐标略有偏移时仍能匹配）。"""
    best = None
    best_iou = 0.0
    for cand in face_candidates:
        ov = iou(
            tuple(map(int, bbox)),
            (cand['x'], cand['y'], cand['width'], cand['height']),
        )
        if ov > best_iou:
            best_iou = ov
            best = cand
    if best_iou < 0.18:
        return None
    return best


def _is_viable_monitor_face(w, h, image_shape, relaxed=False):
    ih, iw = image_shape[:2]
    min_px = int(_calibration.get('monitor_min_face_px', 52))
    min_area = float(_calibration.get('monitor_min_face_area_ratio', 0.01))
    if relaxed:
        min_px = max(40, int(min_px * 0.78))
        min_area = min_area * 0.65
    area_ratio = float(w * h) / max(1.0, ih * iw)
    return int(w) >= min_px and int(h) >= min_px and area_ratio >= min_area


def _dedupe_same_student_face_results(face_results):
    """同帧内同一学生只能保留一张脸（置信度最高者）。"""
    if len(face_results) < 2:
        return face_results
    assigned = set()
    indexed = list(enumerate(face_results))
    indexed.sort(
        key=lambda item: (
            -float(item[1].get('confidence', 0.0)),
            item[1].get('bbox', [0])[0],
        )
    )
    keep_flags = [True] * len(face_results)
    for idx, row in indexed:
        ms = row.get('matched_student')
        if not ms:
            continue
        sid = str(ms.get('id', ''))
        if not sid:
            continue
        if sid in assigned:
            keep_flags[idx] = False
            continue
        assigned.add(sid)
    out = []
    for idx, row in enumerate(face_results):
        if keep_flags[idx]:
            out.append(row)
            continue
        cleared = dict(row)
        cleared['matched_student'] = None
        iq = dict(cleared.get('identity_quality') or {})
        reasons = list(iq.get('reject_reasons') or [])
        reasons.append('duplicate_student_deduped')
        iq['reject_reasons'] = reasons
        cleared['identity_quality'] = iq
        cleared['identity_match_source'] = 'none'
        out.append(cleared)
    return out


def _match_track_id(bbox, now_ts):
    tracks = _state_tracker['tracks']
    best_id = None
    best_score = -1.0
    bx = tuple(map(int, bbox))
    bcx, bcy = _center(bx)

    track_ttl = float(_calibration.get('track_ttl_sec', 8.0))
    for tid, tr in list(tracks.items()):
        if (now_ts - tr.get('last_seen', 0.0)) > track_ttl:
            continue
        tb = tr.get('bbox')
        if not tb:
            continue
        iou_v = iou(bx, tb)
        tcx, tcy = _center(tb)
        center_dist = ((bcx - tcx) ** 2 + (bcy - tcy) ** 2) ** 0.5
        norm = max(1.0, max(tb[2], tb[3], bx[2], bx[3]))
        proximity = max(0.0, 1.0 - center_dist / (norm * 2.2))
        score = iou_v * 0.75 + proximity * 0.25
        if score > best_score:
            best_score = score
            best_id = tid

    match_thr = float(_calibration.get('track_match_score', 0.32))
    if best_id is not None and best_score >= match_thr:
        tracks[best_id]['last_seen'] = now_ts
        return best_id

    tid = _state_tracker['next_id']
    _state_tracker['next_id'] += 1
    tracks[tid] = {
        'bbox': bx,
        'eye_history': [],
        'last_seen': now_ts,
        'identity_cache': None,
        'track_id': tid,
    }
    # region agent log
    _debug_log('monitor_track_created', {
        'trackId': tid,
        'bestScore': round(float(best_score), 4),
        'prevTrackId': best_id,
    }, 'H-F')
    # endregion
    return tid


def _stabilize_head_state_mode(states):
    """低头需占缓冲帧多数才输出 head_down，减少抬头偶发误判。"""
    if not states:
        return 'looking_forward'
    down_n = sum(1 for s in states if s == 'head_down')
    if down_n >= max(2, (len(states) + 1) // 2):
        return 'head_down'
    for prefer in (
        'looking_forward',
        'head_up',
        'looking_left',
        'looking_right',
        'eyes_closed_both',
        'eyes_closed_single',
    ):
        if prefer in states:
            return prefer
    return states[-1]


def _monitor_state_mode(state_buf):
    """众数；平局时优先当前（最新）帧的状态。"""
    states = list(state_buf)
    if not states:
        return 'looking_forward'
    counts = {}
    for s in states:
        counts[s] = counts.get(s, 0) + 1
    best_c = max(counts.values())
    cand = [s for s in counts if counts[s] == best_c]
    if len(cand) == 1:
        return cand[0]
    last = states[-1]
    if last in cand:
        return last
    for s in reversed(states):
        if s in cand:
            return s
    return states[-1]


def _stabilize_face_state(bbox, raw_state, raw_score, raw_eye_status, now_ts, track_id=None):
    tid = int(track_id) if track_id is not None else _match_track_id(bbox, now_ts)
    track = _state_tracker['tracks'][tid]

    old_bbox = track.get('bbox', tuple(map(int, bbox)))
    nx, ny, nw, nh = map(int, bbox)
    ox, oy, ow, oh = old_bbox
    smooth_bbox = (
        int(round(ox * 0.3 + nx * 0.7)),
        int(round(oy * 0.3 + ny * 0.7)),
        int(round(ow * 0.3 + nw * 0.7)),
        int(round(oh * 0.3 + nh * 0.7)),
    )
    track['bbox'] = smooth_bbox
    track['last_seen'] = now_ts

    win = max(1, int(getattr(Config, 'VISION_MONITOR_AGG_FRAMES', 3)))
    sb = track.get('monitor_score_buf')
    stb = track.get('monitor_state_buf')
    if (
        not isinstance(sb, deque) or sb.maxlen != win
        or not isinstance(stb, deque) or stb.maxlen != win
    ):
        track['monitor_score_buf'] = deque(maxlen=win)
        track['monitor_state_buf'] = deque(maxlen=win)
        sb = track['monitor_score_buf']
        stb = track['monitor_state_buf']
    sb.append(float(raw_score))
    stb.append(raw_state)

    agg_score = sum(sb) / max(1, len(sb))
    agg_state, state_locked = stabilize_head_state_mode(
        list(stb),
        track.get('state_locked'),
    )
    track['state_locked'] = state_locked

    eye_history = track.get('eye_history', [])
    eye_history.append(raw_eye_status)
    eye_max = int(getattr(Config, 'VISION_TRACK_EYE_HISTORY', 5))
    if len(eye_history) > eye_max:
        eye_history = eye_history[-eye_max:]
    track['eye_history'] = eye_history

    stable_eye = raw_eye_status
    if agg_state == 'eyes_closed_both':
        stable_eye = 'both_closed'
    elif agg_state == 'eyes_closed_single':
        stable_eye = 'single_closed'
    elif eye_history:
        stable_eye = max(set(eye_history), key=eye_history.count)

    # 周期清理过期轨迹，避免追踪字典无限增长
    if len(_state_tracker['tracks']) > 32:
        for k in list(_state_tracker['tracks'].keys()):
            if (now_ts - _state_tracker['tracks'][k].get('last_seen', 0.0)) > 2.5:
                del _state_tracker['tracks'][k]

    return {
        'bbox': smooth_bbox,
        'state': agg_state,
        'attention_score': round(agg_score, 2),
        'eye_status': stable_eye,
        'track_id': tid,
    }


def _compute_frame_classroom_rates(results):
    total = len(results)
    if total <= 0:
        return {
            'head_down_rate': 0.0,
            'head_up_rate': 0.0,
            'eyes_closed_rate': 0.0,
            'turning_head_rate': 0.0,
        }

    head_down = 0
    head_up = 0
    eyes_closed = 0
    turning = 0

    for r in results:
        s = r.get('state_type')
        if s == 'head_down':
            head_down += 1
        if s == 'head_up':
            head_up += 1
        if s in ('eyes_closed_both', 'eyes_closed_single'):
            eyes_closed += 1
        if s in ('looking_left', 'looking_right'):
            turning += 1

    return {
        'head_down_rate': round(head_down / total * 100, 1),
        'head_up_rate': round(head_up / total * 100, 1),
        'eyes_closed_rate': round(eyes_closed / total * 100, 1),
        'turning_head_rate': round(turning / total * 100, 1),
    }


def _update_classroom_stats_window(frame_rates, now_ts):
    samples = _classroom_stats_window['samples']
    window_sec = float(getattr(Config, 'VISION_CLASSROOM_STATS_WINDOW_SEC', 5.0))
    _classroom_stats_window['window_sec'] = window_sec

    samples.append({
        'ts': now_ts,
        'head_down_rate': float(frame_rates.get('head_down_rate', 0.0)),
        'head_up_rate': float(frame_rates.get('head_up_rate', 0.0)),
        'eyes_closed_rate': float(frame_rates.get('eyes_closed_rate', 0.0)),
        'turning_head_rate': float(frame_rates.get('turning_head_rate', 0.0)),
    })

    cutoff = now_ts - window_sec
    samples = [s for s in samples if s['ts'] >= cutoff]
    _classroom_stats_window['samples'] = samples

    if not samples:
        return {
            'windowSec': window_sec,
            'headDownRate': 0.0,
            'headUpRate': 0.0,
            'eyesClosedRate': 0.0,
            'turningHeadRate': 0.0,
            'sampleCount': 0,
        }

    n = float(len(samples))
    return {
        'windowSec': window_sec,
        'headDownRate': round(sum(s['head_down_rate'] for s in samples) / n, 1),
        'headUpRate': round(sum(s['head_up_rate'] for s in samples) / n, 1),
        'eyesClosedRate': round(sum(s['eyes_closed_rate'] for s in samples) / n, 1),
        'turningHeadRate': round(sum(s['turning_head_rate'] for s in samples) / n, 1),
        'sampleCount': int(n),
    }


def _pose_weight_candidates() -> list:
    """YOLO11n-pose 权重查找顺序（本地 models/ → Ultralytics 自动下载）。"""
    name = str(getattr(Config, 'VISION_POSE_MODEL', DEFAULT_POSE_WEIGHT) or DEFAULT_POSE_WEIGHT).strip()
    back = backend_dir()
    root = project_root()
    raw = [
        os.path.join(back, 'models', name),
        os.path.join(root, 'models', name),
        name,
        # 迁移期兼容旧权重
        os.path.join(back, 'models', 'yolov8n-pose.pt'),
        'yolov8n-pose.pt',
    ]
    seen = set()
    out = []
    for item in raw:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _init_pose_model():
    """加载 YOLO11n-pose（人体框 + 17 关键点，替代原 YOLOv10 + YOLOv8-pose 双路）。"""
    global _pose_model, _pose_ready, _pose_model_path
    if _pose_ready and _pose_model is not None:
        return True
    try:
        from ultralytics import YOLO
    except Exception as e:
        logger.warning('[YOLO11-Pose] ultralytics 不可用: %s', e)
        _pose_ready = False
        return False

    import shutil
    import tempfile

    prev_offline = os.environ.get('YOLO_OFFLINE')
    for weight in _pose_weight_candidates():
        try:
            model_path = weight
            if os.path.isfile(weight):
                size = os.path.getsize(weight)
                if size < 5_000_000:
                    logger.warning('[YOLO11-Pose] 权重过小，跳过: %s (%d bytes)', weight, size)
                    continue
                os.environ['YOLO_OFFLINE'] = 'true'
                tmp_model = os.path.join(
                    tempfile.gettempdir(),
                    f'pose_runtime_{os.path.basename(weight)}',
                )
                shutil.copy2(weight, tmp_model)
                model_path = tmp_model
            _pose_model = YOLO(model_path)
            _pose_ready = True
            _pose_model_path = weight if os.path.isfile(weight) else str(model_path)
            logger.info('[YOLO11-Pose] 已加载权重: %s', _pose_model_path)
            return True
        except Exception as e:
            logger.warning('[YOLO11-Pose] 加载失败 %s: %s', weight, e)
            continue

    _pose_ready = False
    _pose_model_path = None
    if prev_offline is None:
        os.environ.pop('YOLO_OFFLINE', None)
    else:
        os.environ['YOLO_OFFLINE'] = prev_offline
    logger.warning('[YOLO11-Pose] 初始化失败，监控将仅使用人脸启发式')
    return False


def get_pose_model_status() -> dict:
    """供健康检查 / 调试：姿态模型就绪状态。"""
    return {
        'pose_ready': bool(_pose_ready),
        'pose_model_path': _pose_model_path,
        'pose_model': str(getattr(Config, 'VISION_POSE_MODEL', DEFAULT_POSE_WEIGHT)),
    }


def _analyze_pose_keypoints(
    image_bgr,
    imgsz: Optional[int] = None,
    conf: Optional[float] = None,
    iou: Optional[float] = None,
    use_track: Optional[bool] = None,
):
    """
    单路推理：人体检测框 + COCO 17 关键点 + 可选 ByteTrack 跟踪 ID。
    返回 persons 列表，每项含 bbox / keypoints / pose_confidence / person_track_id。
    """
    if not _init_pose_model():
        return {'ready': False, 'persons': []}
    try:
        infer_imgsz = int(imgsz if imgsz is not None else Config.VISION_POSE_IMGSZ)
        infer_conf = float(conf if conf is not None else Config.VISION_POSE_CONF)
        infer_iou = float(iou if iou is not None else Config.VISION_POSE_IOU)
        do_track = (
            bool(use_track)
            if use_track is not None
            else bool(getattr(Config, 'VISION_POSE_USE_TRACK', True))
        )
        common_kw = dict(
            source=image_bgr,
            imgsz=infer_imgsz,
            conf=infer_conf,
            iou=infer_iou,
            verbose=False,
        )
        preds = None
        if do_track:
            try:
                preds = _pose_model.track(persist=True, **common_kw)
            except Exception as e:
                logger.debug('[YOLO11-Pose] track() 回退 predict(): %s', e)
        if preds is None:
            preds = _pose_model.predict(**common_kw)
        if not preds:
            return {'ready': True, 'persons': []}
        result = preds[0]
        if result.boxes is None or result.keypoints is None:
            return {'ready': True, 'persons': []}

        xyxy = result.boxes.xyxy.cpu().numpy()
        confs = result.boxes.conf.cpu().numpy()
        kxy = result.keypoints.xy.cpu().numpy()
        kconf = None
        try:
            if getattr(result.keypoints, 'conf', None) is not None:
                kconf = result.keypoints.conf.cpu().numpy()
        except Exception:
            kconf = None
        track_ids = None
        try:
            if hasattr(result.boxes, 'id') and result.boxes.id is not None:
                track_ids = result.boxes.id.cpu().numpy().astype(int)
        except Exception:
            track_ids = None

        out = []
        for i in range(len(xyxy)):
            x1, y1, x2, y2 = xyxy[i]
            box = [int(x1), int(y1), max(1, int(x2 - x1)), max(1, int(y2 - y1))]
            pts = kxy[i].tolist() if i < len(kxy) else []
            item = {
                'bbox': box,
                'confidence': float(confs[i]),
                'keypoints': pts,
                'keypoint_confidences': (
                    kconf[i].tolist() if kconf is not None and i < len(kconf) else []
                ),
                'pose_confidence': float(confs[i]),
            }
            if track_ids is not None and i < len(track_ids):
                tid = int(track_ids[i])
                if tid >= 0:
                    item['person_track_id'] = tid
            out.append(item)
        return {'ready': True, 'persons': out}
    except Exception as e:
        logger.warning('[YOLO11-Pose] 推理失败: %s', e)
        return {'ready': bool(_pose_ready), 'persons': []}


def _face_rel_y_in_person(face_bbox, person_bbox) -> Optional[float]:
    """人脸中心在人体框内的纵向相对位置 0=顶 1=底；低头看桌时通常偏大。"""
    if not person_bbox:
        return None
    fx, fy, fw, fh = face_bbox
    px, py, pw, ph = person_bbox
    if ph <= 0:
        return None
    return (fy + fh / 2.0 - py) / float(ph)


def _pose_behavior_flags(person_bbox, keypoints, keypoint_confidences=None, pose_confidence=0.0):
    if not keypoints or len(keypoints) < 11:
        return {
            'handRaised': False,
            'headDownPose': False,
            'headUpPose': False,
            'turningHeadPose': False,
            'poseReliable': False,
        }
    pose_min_conf = float(getattr(Config, 'VISION_POSE_MIN_CONFIDENCE', 0.3))
    kp_min_conf = float(getattr(Config, 'VISION_POSE_KEYPOINT_MIN_CONFIDENCE', 0.35))
    if float(pose_confidence or 0.0) < pose_min_conf:
        return {
            'handRaised': False,
            'headDownPose': False,
            'headUpPose': False,
            'turningHeadPose': False,
            'poseReliable': False,
        }

    def _kp_conf(i):
        if not keypoint_confidences or i >= len(keypoint_confidences):
            return 0.0
        try:
            return float(keypoint_confidences[i])
        except Exception:
            return 0.0

    def _is_valid(i):
        if i >= len(keypoints):
            return False
        pt = keypoints[i]
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            return False
        return _kp_conf(i) >= kp_min_conf

    # COCO indices: nose=0, l_shoulder=5, r_shoulder=6, l_wrist=9, r_wrist=10
    nose = keypoints[0] if _is_valid(0) else None
    ls = keypoints[5] if _is_valid(5) else None
    rs = keypoints[6] if _is_valid(6) else None
    lw = keypoints[9] if _is_valid(9) else None
    rw = keypoints[10] if _is_valid(10) else None

    if ls is None or rs is None:
        return {
            'handRaised': False,
            'headDownPose': False,
            'headUpPose': False,
            'turningHeadPose': False,
            'poseReliable': False,
        }

    sh_y = (ls[1] + rs[1]) / 2.0
    sh_x = (ls[0] + rs[0]) / 2.0
    sh_w = max(abs(rs[0] - ls[0]), 35.0)
    wrist_offset = float(getattr(Config, 'VISION_HAND_RAISE_WRIST_OFFSET_PX', 16.0))
    left_raise = bool(lw is not None and lw[1] < sh_y - wrist_offset)
    right_raise = bool(rw is not None and rw[1] < sh_y - wrist_offset)
    hand_raised = left_raise or right_raise
    nose_below_px = float(getattr(Config, 'HEAD_POSE_NOSE_BELOW_SHOULDER_PX', 18.0))
    nose_ratio = float(getattr(Config, 'HEAD_NOSE_BELOW_SHOULDER_RATIO', 0.10))
    nose_thr = max(nose_below_px, sh_w * nose_ratio)
    head_down = bool(nose is not None and nose[1] > sh_y + nose_thr)
    head_up = bool(nose is not None and nose[1] < sh_y - 18)
    turn_ratio = float(getattr(Config, 'HEAD_TURN_NOSE_OFFSET_RATIO', 0.28))
    turn_px = max(12.0, sh_w * turn_ratio)
    turning = bool(nose is not None and abs(nose[0] - sh_x) > turn_px)

    trunk_bow = False
    if nose is not None and len(keypoints) > 12:
        lh = keypoints[11] if _is_valid(11) else None
        rh = keypoints[12] if _is_valid(12) else None
        if lh is not None and rh is not None:
            hip_y = (lh[1] + rh[1]) / 2.0
            torso_h = hip_y - sh_y
            if torso_h > sh_w * 0.35:
                bow_ratio = (nose[1] - sh_y) / torso_h
                bow_min = float(getattr(Config, 'HEAD_TRUNK_BOW_RATIO_MIN', 0.32))
                trunk_bow = bow_min <= bow_ratio <= 0.88

    pose_reliable = bool((lw is not None or rw is not None) and ls is not None and rs is not None)
    return {
        'handRaised': bool(hand_raised),
        'headDownPose': bool(head_down or trunk_bow),
        'headUpPose': bool(head_up),
        'turningHeadPose': bool(turning),
        'trunkBowPose': bool(trunk_bow),
        'poseReliable': pose_reliable,
    }


def _find_person_for_face(face_bbox, persons):
    if not persons:
        return None
    fx, fy, fw, fh = face_bbox
    fc = (fx + fw / 2.0, fy + fh / 2.0)
    best = None
    best_score = -1.0
    max_center_dist_ratio = float(getattr(Config, 'VISION_POSE_FACE_PERSON_MAX_CENTER_DIST_RATIO', 0.42))
    for p in persons:
        px, py, pw, ph = p['bbox']
        contains = (px <= fc[0] <= px + pw) and (py <= fc[1] <= py + ph)
        overlap = iou(face_bbox, p['bbox'])
        person_center = (px + pw / 2.0, py + ph / 2.0)
        center_dist = ((fc[0] - person_center[0]) ** 2 + (fc[1] - person_center[1]) ** 2) ** 0.5
        norm = max(1.0, float(max(pw, ph)))
        center_ratio = center_dist / norm
        if not contains and overlap <= 0.0:
            continue
        if center_ratio > max_center_dist_ratio:
            continue
        min_iou = float(getattr(Config, 'VISION_POSE_FACE_PERSON_MIN_IOU', 0.12))
        if not contains and overlap < min_iou:
            continue
        score = overlap * 0.8 + max(0.0, 1.0 - center_ratio) * 0.2
        if contains:
            score += 0.08
        if score > best_score:
            best_score = score
            best = p
    if best is not None and best_score > 0.01:
        return best
    return None


def _compute_motion_score(current_gray, prev_gray):
    if prev_gray is None or current_gray is None:
        return 0.0
    if current_gray.shape != prev_gray.shape:
        prev_gray = cv2.resize(prev_gray, (current_gray.shape[1], current_gray.shape[0]))
    diff = cv2.absdiff(current_gray, prev_gray)
    return float(np.mean(diff) / 255.0)


def _cosine_similarity(a, b):
    va = np.array(a, dtype=np.float32)
    vb = np.array(b, dtype=np.float32)
    na = float(np.linalg.norm(va))
    nb = float(np.linalg.norm(vb))
    if na <= 1e-8 or nb <= 1e-8:
        return 0.0
    return float(np.dot(va, vb) / (na * nb))


def _parse_registered_templates(known_entry):
    """
    Parse stored face enrollment payload from DB.
    Supports:
    1) Legacy CSV vector string
    2) JSON payload with prototype + templates
    """
    vectors = []
    quality_weights = []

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
            except Exception:
                # fallback to CSV parser
                pass

        try:
            vec = [float(x) for x in text.split(',') if x != '']
            if vec:
                vectors.append(vec)
                quality_weights.append(1.0)
            return vectors, quality_weights
        except Exception:
            return vectors, quality_weights

    if isinstance(known_entry, (list, np.ndarray)):
        vec = list(known_entry)
        if vec:
            vectors.append([float(x) for x in vec])
            quality_weights.append(1.0)
    return vectors, quality_weights


def _extract_reid_embedding(image_bgr, person_bbox, target_dim=128):
    if image_bgr is None or person_bbox is None:
        return [0.0] * target_dim
    ih, iw = image_bgr.shape[:2]
    x, y, w, h = map(int, person_bbox)
    x1 = max(0, x)
    y1 = max(0, y)
    x2 = min(iw, x + w)
    y2 = min(ih, y + h)
    if x2 <= x1 or y2 <= y1:
        return [0.0] * target_dim
    roi = image_bgr[y1:y2, x1:x2]
    if roi.size == 0:
        return [0.0] * target_dim

    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    h_hist = cv2.calcHist([hsv], [0], None, [24], [0, 180]).flatten()
    s_hist = cv2.calcHist([hsv], [1], None, [16], [0, 256]).flatten()
    v_hist = cv2.calcHist([hsv], [2], None, [16], [0, 256]).flatten()

    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    gray = cv2.resize(gray, (64, 128))
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag, ang = cv2.cartToPolar(gx, gy, angleInDegrees=True)
    hog_like, _ = np.histogram(ang, bins=24, range=(0, 360), weights=mag)

    feat = np.concatenate([h_hist, s_hist, v_hist, hog_like]).astype(np.float32)
    s = float(feat.sum())
    if s > 0:
        feat = feat / s
    feat = _resample_vector(feat, target_dim)
    feat = _normalize_vector(feat)
    return [float(x) for x in feat]


def _update_student_reid_bank(student_id, reid_embedding):
    if not student_id or reid_embedding is None:
        return
    old = _student_reid_bank.get(student_id)
    if old is None:
        _student_reid_bank[student_id] = reid_embedding
        return
    old_v = np.array(old, dtype=np.float32)
    new_v = np.array(reid_embedding, dtype=np.float32)
    mixed = old_v * 0.7 + new_v * 0.3
    _student_reid_bank[student_id] = _normalize_vector(mixed)


def _match_student_by_reid(reid_embedding):
    if reid_embedding is None or len(_student_reid_bank) == 0:
        return None
    best_id = None
    best_sim = -1.0
    second_sim = -1.0
    for sid, proto in _student_reid_bank.items():
        sim = _cosine_similarity(reid_embedding, proto)
        if sim > best_sim:
            second_sim = best_sim
            best_sim = sim
            best_id = sid
        elif sim > second_sim:
            second_sim = sim
    margin = best_sim - max(0.0, second_sim)
    sim_thr = float(_calibration.get('reid_similarity', 0.86))
    margin_thr = float(_calibration.get('reid_margin', 0.045))
    if best_sim >= sim_thr and margin >= margin_thr:
        return {'studentId': best_id, 'similarity': round(best_sim, 4), 'margin': round(margin, 4)}
    return None


def _stabilize_identity_for_track(track_id, candidate_student, candidate_confidence, now_ts, face_bbox=None, image_shape=None, current_state=None):
    if track_id is None:
        return candidate_student
    tr = _state_tracker['tracks'].get(track_id)
    if tr is None:
        return candidate_student

    state = tr.get('identity_state')
    if state is None:
        state = {
            'confirmed': None,
            'confirmed_ts': 0.0,
            'votes': {},
        }
    votes = state.get('votes', {})
    # Apply seat-position consistency to candidate confidence in classroom scenes.
    if candidate_student and face_bbox is not None and image_shape is not None:
        sid = str(candidate_student.get('id', ''))
        anc = _student_spatial_anchor.get(sid)
        if anc is not None:
            ih, iw = image_shape[:2]
            fx, fy, fw, fh = map(float, face_bbox)
            cx = (fx + fw / 2.0) / max(1.0, iw)
            cy = (fy + fh / 2.0) / max(1.0, ih)
            dist = ((cx - anc[0]) ** 2 + (cy - anc[1]) ** 2) ** 0.5
            if dist > float(_calibration.get('spatial_gate', 0.22)):
                candidate_confidence *= 0.55
    vote_conf_gate = max(
        float(_calibration.get('min_match_confidence', 0.06)),
        float(_calibration.get('live_face_conf_gate', 0.18))
    )
    fast_boot = _in_fast_identity_bootstrap(now_ts)
    if fast_boot:
        vote_conf_gate = min(vote_conf_gate, 0.10)
    candidate_confident = bool(candidate_student) and float(candidate_confidence) >= vote_conf_gate

    if candidate_student:
        sid = str(candidate_student.get('id', ''))
        if sid:
            if fast_boot and float(candidate_confidence) >= float(
                getattr(Config, 'FACE_MONITOR_FAST_CONFIRM_CONF', 0.22)
            ):
                vote_weight = 2
            else:
                vote_weight = 2 if candidate_confidence >= 0.2 else (1 if candidate_confidence >= vote_conf_gate else 0)
            if vote_weight > 0:
                votes[sid] = votes.get(sid, 0) + vote_weight
    # decay old votes slowly（监控帧率较低时避免几帧内丢票导致姓名闪烁）
    vote_decay = float(_calibration.get('identity_vote_decay', 0.05))
    for sid in list(votes.keys()):
        votes[sid] = max(0, votes[sid] - vote_decay)
        if votes[sid] <= 0:
            votes.pop(sid, None)
    state['votes'] = votes

    confirmed = state.get('confirmed')
    lock_sec = float(_calibration.get('id_lock_sec', 2.2))
    confirm_votes = int(_calibration.get('id_confirm_min_votes', 2))
    switch_votes = int(_calibration.get('id_switch_min_votes', 3))
    if fast_boot:
        confirm_votes = 1
        fast_conf = float(getattr(Config, 'FACE_MONITOR_FAST_CONFIRM_CONF', 0.22))
        if (
            confirmed is None
            and candidate_student
            and float(candidate_confidence) >= fast_conf
        ):
            confirmed = candidate_student
            state['confirmed_ts'] = now_ts

    if confirmed is None:
        if candidate_student:
            sid = str(candidate_student.get('id', ''))
            if votes.get(sid, 0) >= confirm_votes:
                confirmed = candidate_student
                state['confirmed_ts'] = now_ts
    else:
        current_sid = str(confirmed.get('id', ''))
        within_lock = (now_ts - float(state.get('confirmed_ts', 0.0))) <= lock_sec
        if candidate_student:
            cand_sid = str(candidate_student.get('id', ''))
            if cand_sid != current_sid and not within_lock:
                can_switch = True
                if face_bbox is not None and image_shape is not None:
                    anc = _student_spatial_anchor.get(cand_sid)
                    if anc is not None:
                        ih, iw = image_shape[:2]
                        fx, fy, fw, fh = map(float, face_bbox)
                        cx = (fx + fw / 2.0) / max(1.0, iw)
                        cy = (fy + fh / 2.0) / max(1.0, ih)
                        dist = ((cx - anc[0]) ** 2 + (cy - anc[1]) ** 2) ** 0.5
                        can_switch = dist <= float(_calibration.get('spatial_switch_gate', 0.16))
                required_votes = switch_votes
                if current_state == 'head_down':
                    required_votes += int(_calibration.get('head_down_switch_extra_votes', 2))
                if can_switch and votes.get(cand_sid, 0) >= required_votes:
                    confirmed = candidate_student
                    state['confirmed_ts'] = now_ts
            elif cand_sid == current_sid:
                state['confirmed_ts'] = now_ts

    state['confirmed'] = confirmed
    tr['identity_state'] = state
    if confirmed is not None and face_bbox is not None and image_shape is not None:
        sid = str(confirmed.get('id', ''))
        ih, iw = image_shape[:2]
        fx, fy, fw, fh = map(float, face_bbox)
        cx = (fx + fw / 2.0) / max(1.0, iw)
        cy = (fy + fh / 2.0) / max(1.0, ih)
        old = _student_spatial_anchor.get(sid)
        if old is None:
            _student_spatial_anchor[sid] = (cx, cy)
        else:
            _student_spatial_anchor[sid] = (old[0] * 0.86 + cx * 0.14, old[1] * 0.86 + cy * 0.14)
    if confirmed is None and candidate_student is not None:
        out_student = candidate_student
    elif confirmed is not None:
        if candidate_student is None:
            out_student = confirmed
        else:
            cand_sid = str(candidate_student.get('id', ''))
            cur_sid = str(confirmed.get('id', ''))
            if cand_sid == cur_sid or float(candidate_confidence) >= vote_conf_gate:
                out_student = candidate_student
            else:
                out_student = confirmed
    else:
        out_student = None
    return out_student


def get_calibration():
    payload = dict(_calibration)
    payload['profile'] = _calibration_profile
    payload['cameraDistanceM'] = float(getattr(Config, 'CAMERA_DISTANCE_M', 10.0))
    payload['cameraFovDeg'] = float(getattr(Config, 'CAMERA_FOV_DEG', 78.0))
    return payload


def update_calibration(data: dict):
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
        'live_face_conf_gate'
    }
    int_keys = {'id_confirm_min_votes', 'id_switch_min_votes', 'head_down_switch_extra_votes', 'face_reid_consistency_required'}
    for k, v in data.items():
        if k in float_keys:
            try:
                _calibration[k] = float(v)
            except Exception:
                pass
        elif k in int_keys:
            try:
                _calibration[k] = int(v)
            except Exception:
                pass
    if any(k in data for k in list(float_keys) + list(int_keys)):
        _calibration_profile = 'manual'
    return get_calibration()


def _get_system_load():
    now = time.perf_counter()
    cache = _system_load_cache
    if (now - cache['ts']) >= cache.get('interval_sec', 2.0):
        try:
            import psutil
            cache['cpu'] = psutil.cpu_percent(interval=0.0)
            cache['memory'] = psutil.virtual_memory().percent
        except Exception:
            pass
        cache['ts'] = now
    return cache['cpu'], cache['memory']


def _apply_startup_calibration_profile():
    global _calibration_profile
    profile = str(getattr(Config, 'RECOG_CALIBRATION_PROFILE', 'classroom_mid')).strip()
    if profile not in _calibration_profiles:
        profile = 'classroom_mid'

    # Auto-select by distance/fov if profile not explicitly trusted.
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
    logger.info(f"[Calib] startup profile={profile}, distance={distance_m}m, fov={fov_deg}deg")


def _update_behavior_context(
    track_id,
    state,
    face_bbox,
    person_bbox,
    image_bgr,
    now_ts,
    pose_flags=None,
    *,
    keypoints=None,
    pitch_deg=None,
    aspect_ratio=None,
    face_rel_y_in_person=None,
    eye_closed=False,
):
    tracks = _state_tracker['tracks']
    tr = tracks.get(track_id)
    if tr is None:
        return {
            'behavior': 'normal',
            'headDownDurationSec': 0.0,
            'writingActive': False,
            'writingConfirmed': False,
            'handRaised': False,
            'sleepingOnDesk': False,
            'concentrationTag': 'medium',
            'writingInfo': {},
        }
    if 'behavior' not in tr:
        tr['behavior'] = {
            'down_start': None,
            'writing_ema': 0.0,
            'upper_motion_ema': 0.0,
            'prev_write_gray': None,
            'prev_upper_gray': None,
            'last_seen': now_ts,
            'hand_raise_true_streak': 0,
            'hand_raise_false_streak': 0,
            'hand_raise_latched': False,
            'writing_streak_sec': 0.0,
            'writing_last_ts': None,
        }
    b = tr['behavior']
    b['last_seen'] = now_ts

    px, py, pw, ph = person_bbox if person_bbox is not None else face_bbox
    px = max(0, int(px)); py = max(0, int(py)); pw = max(1, int(pw)); ph = max(1, int(ph))
    ih, iw = image_bgr.shape[:2]
    px2 = min(iw, px + pw); py2 = min(ih, py + ph)
    if px2 <= px or py2 <= py:
        px, py, pw, ph = face_bbox
        px2 = min(iw, px + pw); py2 = min(ih, py + ph)

    upper_roi = image_bgr[py:py + max(1, int((py2 - py) * 0.35)), px:px2]
    write_y1 = py + int((py2 - py) * 0.55)
    write_roi = image_bgr[write_y1:py2, px:px2]
    upper_gray = cv2.cvtColor(upper_roi, cv2.COLOR_BGR2GRAY) if upper_roi.size > 0 else None
    write_gray = cv2.cvtColor(write_roi, cv2.COLOR_BGR2GRAY) if write_roi.size > 0 else None
    if upper_gray is not None:
        upper_gray = cv2.GaussianBlur(upper_gray, (5, 5), 0)
    if write_gray is not None:
        write_gray = cv2.GaussianBlur(write_gray, (5, 5), 0)

    write_motion = _compute_motion_score(write_gray, b.get('prev_write_gray'))
    upper_motion = _compute_motion_score(upper_gray, b.get('prev_upper_gray'))
    b['prev_write_gray'] = write_gray
    b['prev_upper_gray'] = upper_gray
    b['writing_ema'] = b.get('writing_ema', 0.0) * 0.72 + write_motion * 0.28
    b['upper_motion_ema'] = b.get('upper_motion_ema', 0.0) * 0.75 + upper_motion * 0.25

    # 仅当最终状态为低头时累计时长（抬头/正视立即清零）
    if state == 'head_down':
        if b.get('down_start') is None:
            b['down_start'] = now_ts
    else:
        b['down_start'] = None

    down_duration = (now_ts - b['down_start']) if b.get('down_start') is not None else 0.0
    desk_motion_active = b['writing_ema'] >= float(getattr(Config, 'WRITING_DESK_MOTION_EMA_MIN', 0.038))
    motion_threshold = float(getattr(Config, 'VISION_HAND_RAISE_MOTION_EMA_THRESHOLD', 0.06))
    pose_flags = pose_flags or {}
    beh_detect = pose_flags.get('behaviorDetect') or {}
    # Keep motion branch available when pose is temporarily unavailable under load.
    hand_raised_motion = (state in ('head_up', 'looking_forward')) and (b['upper_motion_ema'] >= motion_threshold)

    fx, fy, fw, fh = face_bbox
    rel_face_h = fh / float(max(1, ph))
    rel_face_y = (fy + fh / 2.0 - py) / float(max(1, ph))
    sleeping_on_desk = (
        state == 'head_down'
        and rel_face_h < 0.24
        and rel_face_y > 0.6
        and not desk_motion_active
        and bool(pose_flags.get('headDownPose'))
    )
    if beh_detect.get('sleepDetect'):
        sleeping_on_desk = True
    if (
        pose_flags.get('headDownPose', False)
        and pose_flags.get('poseReliable')
        and not desk_motion_active
        and rel_face_y > 0.56
    ):
        sleeping_on_desk = True

    det_hr = float((pose_flags.get('behaviorDetect') or {}).get('hand_raise_score', 0.0))
    hand_raised_raw = hand_raise_frame_evidence(
        pose_flags=pose_flags,
        upper_motion_raised=hand_raised_motion,
        det_hand_score=det_hr,
    )
    confirm_frames = max(1, int(getattr(Config, 'VISION_HAND_RAISE_CONFIRM_FRAMES', 2)))
    release_frames = max(1, int(getattr(Config, 'VISION_HAND_RAISE_RELEASE_FRAMES', 2)))
    if hand_raised_raw:
        b['hand_raise_true_streak'] = int(b.get('hand_raise_true_streak', 0)) + 1
        b['hand_raise_false_streak'] = 0
    else:
        b['hand_raise_false_streak'] = int(b.get('hand_raise_false_streak', 0)) + 1
        b['hand_raise_true_streak'] = 0
    if b['hand_raise_true_streak'] >= confirm_frames:
        b['hand_raise_latched'] = True
    elif b['hand_raise_false_streak'] >= release_frames:
        b['hand_raise_latched'] = False
    hand_raised = bool(b.get('hand_raise_latched', False))

    person_bbox_tuple = tuple(map(int, person_bbox)) if person_bbox is not None else tuple(map(int, face_bbox))
    writing_last = b.get('writing_last_ts')
    w_dt = 0.0
    if writing_last is not None and now_ts > writing_last:
        w_dt = min(0.5, now_ts - writing_last)
    b['writing_last_ts'] = now_ts

    frame_eval = evaluate_writing_frame(
        track_id,
        keypoints or [],
        person_bbox_tuple,
        pitch_deg=pitch_deg,
        pose_flags=pose_flags,
        aspect_ratio=aspect_ratio,
        face_rel_y_in_person=face_rel_y_in_person,
        hand_raised=hand_raised,
        eye_closed=eye_closed,
        write_motion_ema=float(b.get('writing_ema', 0.0)),
        detection_flags=beh_detect,
    )
    if frame_eval.get('writing_frame_active'):
        b['writing_streak_sec'] = float(b.get('writing_streak_sec', 0.0)) + w_dt
    else:
        b['writing_streak_sec'] = 0.0

    writing_confirmed = confirm_writing(
        track_id,
        float(b.get('writing_streak_sec', 0.0)),
        frame_eval,
    )
    writing_active = bool(writing_confirmed)
    if not bool(getattr(Config, 'BEHAVIOR_REQUIRE_PEN_FOR_WRITING', True)):
        writing_active = bool(
            writing_confirmed
            or (
                b['writing_ema'] >= float(getattr(Config, 'WRITING_DESK_MOTION_EMA_MIN', 0.038))
                and frame_eval.get('head_down_mild')
            )
        )

    writing_info = {
        **frame_eval,
        'writing_streak_sec': round(float(b.get('writing_streak_sec', 0.0)), 2),
        'writing_confirmed': writing_confirmed,
    }

    if down_duration >= 30.0:
        if sleeping_on_desk and not writing_active:
            concentration_tag = 'low'
            behavior = 'sleep_like_head_down'
        elif writing_active:
            concentration_tag = 'high'
            behavior = 'focused_writing_head_down'
        else:
            concentration_tag = 'medium'
            behavior = 'long_head_down_reading'
    else:
        concentration_tag = 'high' if writing_active else ('medium' if state == 'head_down' else 'high')
        behavior = 'normal'

    return {
        'behavior': behavior,
        'headDownDurationSec': round(down_duration, 1),
        'writingActive': bool(writing_active),
        'writingConfirmed': bool(writing_confirmed),
        'handRaised': bool(hand_raised),
        'sleepingOnDesk': bool(sleeping_on_desk),
        'concentrationTag': concentration_tag,
        'poseFlags': pose_flags,
        'writingInfo': writing_info,
    }


def _init_dnn_face_detector():
    global _dnn_face_net, _dnn_ready
    if _dnn_ready and _dnn_face_net is not None:
        return True

    root = project_root()
    candidates = [
        (
            os.path.join(root, 'open-cv-learning-code', 'model', 'opencv_face_detector.pbtxt'),
            os.path.join(root, 'open-cv-learning-code', 'model', 'opencv_face_detector_uint8.pb'),
        ),
        (
            os.path.join(root, 'open-cv-learning-code', '源代码', 'opencv', '机器学习', 'model', 'opencv_face_detector.pbtxt'),
            os.path.join(root, 'open-cv-learning-code', '源代码', 'opencv', '机器学习', 'model', 'opencv_face_detector_uint8.pb'),
        ),
    ]

    for pbtxt, pb in candidates:
        if os.path.exists(pbtxt) and os.path.exists(pb):
            try:
                import shutil
                import tempfile
                temp_dir = tempfile.gettempdir()
                tmp_pbtxt = os.path.join(temp_dir, 'face_detector.pbtxt')
                tmp_pb = os.path.join(temp_dir, 'face_detector.pb')
                shutil.copy2(pbtxt, tmp_pbtxt)
                shutil.copy2(pb, tmp_pb)
                _dnn_face_net = cv2.dnn.readNet(tmp_pb, tmp_pbtxt)
                _dnn_ready = True
                logger.info("[Init] ✅ DNN 人脸检测器初始化成功")
                return True
            except Exception as e:
                logger.warning(f"[Init] DNN 初始化失败: {e}")

    _dnn_ready = False
    return False


def _detect_faces_dnn(image_bgr, conf_threshold=None):
    if conf_threshold is None:
        conf_threshold = float(Config.VISION_DNN_FACE_CONF)
    if not _dnn_ready or _dnn_face_net is None:
        return []

    h, w = image_bgr.shape[:2]

    cpu_percent, _ = _get_system_load()
    high_load = cpu_percent > 75

    input_size = (240, 240) if high_load else (300, 300)

    if high_load:
        conf_threshold = max(conf_threshold, 0.65)

    # 对于大图像，先进行缩放
    scale_factor = 1.0
    if w > 1280 or h > 1280:
        scale_factor = 0.75 if high_load else 0.85
        new_w, new_h = int(w * scale_factor), int(h * scale_factor)
        scaled_image = cv2.resize(image_bgr, (new_w, new_h))
        blob = cv2.dnn.blobFromImage(scaled_image, 1.0, input_size, (104.0, 177.0, 123.0))
    else:
        blob = cv2.dnn.blobFromImage(image_bgr, 1.0, input_size, (104.0, 177.0, 123.0))

    _dnn_face_net.setInput(blob)
    detections = _dnn_face_net.forward()

    boxes = []
    for i in range(detections.shape[2]):
        conf = float(detections[0, 0, i, 2])
        if conf < conf_threshold:
            continue

        # 根据缩放因子调整坐标
        w_scale = h_scale = 1.0
        if scale_factor != 1.0:
            w_scale = w / scaled_image.shape[1]
            h_scale = h / scaled_image.shape[0]

        x1 = int(detections[0, 0, i, 3] * (image_bgr.shape[1] if scale_factor == 1.0 else scaled_image.shape[1]) * w_scale)
        y1 = int(detections[0, 0, i, 4] * (image_bgr.shape[0] if scale_factor == 1.0 else scaled_image.shape[0]) * h_scale)
        x2 = int(detections[0, 0, i, 5] * (image_bgr.shape[1] if scale_factor == 1.0 else scaled_image.shape[1]) * w_scale)
        y2 = int(detections[0, 0, i, 6] * (image_bgr.shape[0] if scale_factor == 1.0 else scaled_image.shape[0]) * h_scale)

        x1 = max(0, min(x1, w - 1))
        y1 = max(0, min(y1, h - 1))
        x2 = max(0, min(x2, w))
        y2 = max(0, min(y2, h))
        bw = max(0, x2 - x1)
        bh = max(0, y2 - y1)
        if bw > 0 and bh > 0:
            boxes.append((x1, y1, bw, bh))
    return boxes


def _detect_faces_robust(image_bgr):
    h, w = image_bgr.shape[:2]

    cpu_percent, _ = _get_system_load()
    high_load = cpu_percent > 75

    # 优先 YuNet（与 SFace 录入/监控统一）；快速启动阶段即使高负载也强制 YuNet
    if _use_sface_pipeline() and (not high_load or _in_fast_identity_bootstrap()):
        yunet_boxes = []
        for det in _yunet_detections_for_frame(image_bgr):
            x, y, wb, hb = det['bbox']
            yunet_boxes.append((int(x), int(y), int(wb), int(hb)))
        if yunet_boxes:
            return stabilize_face_boxes(yunet_boxes, image_bgr.shape)

    # 动态调整检测比例
    detect_scale = 1.0
    wide_px = int(Config.VISION_FACE_DETECT_WIDE_PX)
    med_px = int(Config.VISION_FACE_DETECT_MED_PX)

    if w > wide_px:
        detect_scale = 0.55 if high_load else 0.65
    elif w > med_px:
        detect_scale = 0.75 if high_load else 0.85

    # 高负载时进一步降低分辨率
    if high_load and w > 1280:
        detect_scale = min(detect_scale, 0.45)

    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)

    if high_load:
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)
    else:
        enhanced = _adaptive_preprocess(gray)

    work = enhanced
    if detect_scale < 1.0:
        new_w, new_h = int(w * detect_scale), int(h * detect_scale)
        work = cv2.resize(enhanced, (new_w, new_h))

    # 根据负载调整检测参数
    scale_factor = 1.15 if high_load else 1.08
    min_neighbors = 4 if high_load else 6
    min_size = (24, 24) if high_load else (28, 28)

    raw = _cascade_face.detectMultiScale(
        work,
        scaleFactor=scale_factor,
        minNeighbors=min_neighbors,
        minSize=min_size,
        flags=cv2.CASCADE_SCALE_IMAGE
    )
    boxes = [tuple(map(int, b)) for b in raw] if len(raw) > 0 else []

    if detect_scale < 1.0 and boxes:
        inv = 1.0 / detect_scale
        boxes = [(int(x * inv), int(y * inv), int(wb * inv), int(hb * inv)) for (x, y, wb, hb) in boxes]

    boxes = stabilize_face_boxes(boxes, image_bgr.shape)

    # 高负载时减少DNN检测的使用
    if (len(boxes) == 0 or len(boxes) >= 4) and not high_load:
        dnn_boxes = _detect_faces_dnn(image_bgr)
        dnn_boxes = stabilize_face_boxes(dnn_boxes, image_bgr.shape)
        if dnn_boxes:
            boxes = dnn_boxes
    elif len(boxes) == 0 and high_load:
        # 高负载且级联检测失败时，使用简化的DNN检测
        dnn_boxes = _detect_faces_dnn(image_bgr, conf_threshold=0.65)
        if dnn_boxes:
            boxes = dnn_boxes

    return boxes


def _init_cascades():
    global _cascade_face, _cascade_eye, _cascade_profile, _init_status

    # 快速检查，避免不必要的锁竞争
    if _init_status and _cascade_face is not None:
        return True

    # 线程安全初始化
    with _init_lock:
        # 双重检查
        if _init_status and _cascade_face is not None:
            return True

        # 验证必需模型文件（如果配置了）
        if REQUIRED_MODELS:
            try:
                _validate_model_files()
            except FileNotFoundError as e:
                logger.error(f"[Init] 模型文件校验失败: {e}")
                raise RuntimeError(f"缺少必需模型文件，服务无法启动: {e}")

        import shutil, tempfile

        def _load(path):
            if not os.path.exists(path):
                logger.warning(f"[Init] 模型文件不存在: {path}")
                return None
            c = cv2.CascadeClassifier(path)
            if c.empty():
                logger.warning(f"[Init] 模型文件加载失败: {path}")
                return None
            return c

        temp_dir = tempfile.gettempdir()

        # 检查OpenCV级联分类器模型文件
        cascade_base = cv2.data.haarcascades
        required_cascades = [
            ('haarcascade_frontalface_default.xml', 'hc_face.xml', '_cascade_face'),
            ('haarcascade_eye.xml', 'hc_eye.xml', '_cascade_eye'),
            ('haarcascade_profileface.xml', 'hc_profile.xml', '_cascade_profile'),
        ]

        all_cascades_found = True
        for src_name, dst_name, var_name in required_cascades:
            src_path = os.path.join(cascade_base, src_name)
            dst_path = os.path.join(temp_dir, dst_name)

            if os.path.exists(src_path):
                try:
                    shutil.copy2(src_path, dst_path)
                except Exception as e:
                    logger.warning(f"[Init] 复制模型文件失败 {src_name}: {e}")

            classifier = _load(dst_path)
            if var_name == '_cascade_face':
                _cascade_face = classifier
            elif var_name == '_cascade_eye':
                _cascade_eye = classifier
            elif var_name == '_cascade_profile':
                _cascade_profile = classifier

            if classifier is None and var_name == '_cascade_face':
                all_cascades_found = False

        _init_status = all_cascades_found

        # 初始化DNN检测器（可选）
        try:
            _init_dnn_face_detector()
        except Exception as e:
            logger.warning(f"[Init] DNN检测器初始化失败（非必需）: {e}")

        if _init_status:
            logger.info("[Init] ✅ 人脸检测器初始化成功")
        else:
            logger.error("[Init] ❌ 人脸检测器初始化失败：缺少必需模型文件")
            raise RuntimeError("人脸检测器初始化失败：缺少必需模型文件 haarcascade_frontalface_default.xml")

        return _init_status


def detect_faces(image_data: str) -> list:
    """检测图像中的人脸"""
    
    image = decode_payload_bgr(image_data)
    if image is None:
        return []
    
    if not _init_cascades():
        return []
    
    faces = _detect_faces_robust(image)
    
    result = []
    for (x, y, w, h) in faces:
        confidence = min(0.95, 0.7 + (w * h) / (image.shape[0] * image.shape[1]) * 5)
        result.append({
            'x': int(x),
            'y': int(y),
            'width': int(w),
            'height': int(h),
            'confidence': round(confidence, 4)
        })
    
    return result


def _extract_lbp_histogram_features(face_roi_gray):
    face_resized = cv2.resize(face_roi_gray, (128, 128))
    lbp = _compute_lbp(face_resized)
    num_bins = 59
    cell_size = 16
    h, w = lbp.shape
    n_rows = h // cell_size
    n_cols = w // cell_size
    cells = lbp[:n_rows * cell_size, :n_cols * cell_size].reshape(n_rows, cell_size, n_cols, cell_size)
    cells = cells.transpose(0, 2, 1, 3).reshape(-1, cell_size * cell_size)
    hists = np.zeros((cells.shape[0], num_bins), dtype=np.float64)
    for i in range(cells.shape[0]):
        hist, _ = np.histogram(cells[i], bins=num_bins, range=(0, num_bins + 1))
        hist = hist.astype(np.float64)
        s = hist.sum()
        if s > 0:
            hist = hist / s
        hists[i] = hist
    return hists.flatten().tolist()


def _compute_multi_angle_features(face_roi_gray):
    base_feat = _extract_lbp_histogram_features(face_roi_gray)
    augmented = []
    h, w = face_roi_gray.shape
    center = (w / 2.0, h / 2.0)
    for angle in (-6.0, 6.0):
        m = cv2.getRotationMatrix2D(center, angle, 1.0)
        rotated = cv2.warpAffine(face_roi_gray, m, (w, h), borderMode=cv2.BORDER_REPLICATE)
        rot_feat = _extract_lbp_histogram_features(rotated)
        augmented.append(rot_feat)
    if not augmented:
        return base_feat
    all_feats = [base_feat] + augmented
    min_len = min(len(f) for f in all_feats)
    trimmed = [f[:min_len] for f in all_feats]
    avg_feat = np.mean(trimmed, axis=0).tolist()
    return avg_feat


def extract_face_features(image_data: str) -> list:
    """提取人脸特征（录入/比对）— 优先 YuNet + SFace 对齐后 embedding。"""

    if _use_sface_pipeline():
        result, _ = _sface_extract_from_image_data(image_data)
        if result is not None and result.embedding:
            return result.embedding
        return None

    return _extract_face_features_lbp_legacy(image_data)


def _extract_face_features_lbp_legacy(image_data: str) -> list:
    image = decode_payload_bgr(image_data)
    if image is None:
        return None

    if not _init_cascades():
        return None

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    enhanced = _adaptive_preprocess(gray)

    faces = _cascade_face.detectMultiScale(
        enhanced,
        scaleFactor=1.05,
        minNeighbors=4,
        minSize=(35, 35)
    )

    if len(faces) == 0:
        return None

    x, y, w, h = max(faces, key=lambda f: f[2] * f[3])

    pad_w = int(w * 0.2)
    pad_h = int(h * 0.2)

    x1 = max(0, x - pad_w)
    y1 = max(0, y - pad_h)
    x2 = min(gray.shape[1], x + w + pad_w)
    y2 = min(gray.shape[0], y + h + pad_h)

    face_roi = enhanced[y1:y2, x1:x2]
    features = _compute_multi_angle_features(face_roi)

    target_dim = Config.FACE_EMBEDDING_DIMENSION
    if len(features) > target_dim:
        features = features[:target_dim]
    elif len(features) < target_dim:
        features.extend([0.0] * (target_dim - len(features)))

    features = _normalize_vector(features)
    context_vec = _extract_identity_context_feature(image, (x, y, w, h), target_dim)
    fused = []
    for i in range(target_dim):
        fv = features[i] if i < len(features) else 0.0
        cv = context_vec[i] if i < len(context_vec) else 0.0
        fused.append(0.84 * fv + 0.16 * cv)
    fused = _normalize_vector(fused)
    return [round(float(v), 6) for v in fused]


def extract_face_features_with_meta(image_data: str) -> dict:
    """提取人脸特征（含元信息）— 录入增强检测 + SFace/LBP。"""
    image = decode_payload_bgr(image_data)
    if image is None:
        return {'ok': False, 'error': 'decode_failed'}

    enroll_boxes = _collect_enrollment_face_boxes(image)
    if len(enroll_boxes) > 1:
        return {
            'ok': False,
            'error': 'multi_face_in_photo',
            'faceCount': len(enroll_boxes),
            'hint': '照片中检测到多张人脸，请使用仅包含该学生一人的照片进行录入',
        }

    if _use_sface_pipeline():
        face_bbox = _pick_best_enrollment_face_box(image, enroll_boxes)
        meta = _enrollment_extract_sface(image, face_bbox)
        if meta is not None and meta.get('features'):
            return meta
        result, _ = _sface_extract_from_image_data(image_data)
        if result is not None and result.embedding:
            svc = _get_embedding_service()
            q = svc.quality_to_dict(result.quality) if svc else {'ok': True, 'score': 0.5}
            if not q.get('ok') and float(q.get('score', 0)) >= 0.25:
                q['ok'] = True
            x, y, w, h = result.face_box
            return {
                'ok': q['ok'],
                'features': result.embedding,
                'quality': q,
                'faceBox': [int(x), int(y), int(w), int(h)],
                'method': 'yunet_sface',
            }
        svc = _get_embedding_service()
        if svc and not svc.has_detector():
            err = 'no_face_detector_model'
        elif svc and not svc.has_recognizer():
            err = 'no_face_recognizer_model'
        else:
            err = 'no_face'
        return {'ok': False, 'error': err}

    if not _init_cascades():
        return {'ok': False, 'error': 'cascade_not_ready'}

    face_bbox = _detect_faces_enrollment_robust(image)
    if face_bbox is None:
        return {'ok': False, 'error': 'no_face'}

    x, y, w, h = face_bbox
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    enhanced = _adaptive_preprocess(gray)
    pad_w = int(w * 0.2)
    pad_h = int(h * 0.2)
    x1 = max(0, x - pad_w)
    y1 = max(0, y - pad_h)
    x2 = min(gray.shape[1], x + w + pad_w)
    y2 = min(gray.shape[0], y + h + pad_h)
    face_roi = enhanced[y1:y2, x1:x2]
    q = _evaluate_face_roi_quality(face_roi, image.shape, (x, y, w, h))
    features = _compute_multi_angle_features(face_roi)
    target_dim = Config.FACE_EMBEDDING_DIMENSION
    if len(features) > target_dim:
        features = features[:target_dim]
    elif len(features) < target_dim:
        features.extend([0.0] * (target_dim - len(features)))
    feat = [round(float(v), 6) for v in _normalize_vector(features)]
    return {
        'ok': q['ok'],
        'features': feat,
        'quality': q,
        'faceBox': [int(x), int(y), int(w), int(h)],
        'method': 'lbp_legacy',
    }


def extract_face_features_from_roi(face_roi, image_bgr=None, face_bbox=None) -> list:
    """
    实时监控特征提取：整帧 YuNet 匹配 + SFace alignCrop（与录入一致）。
    """
    if image_bgr is not None and face_bbox is not None and _use_sface_pipeline():
        result = _sface_extract_for_bbox(image_bgr, tuple(map(int, face_bbox)))
        if result is not None and result.embedding:
            return result.embedding

    if face_roi is None or getattr(face_roi, "size", 0) == 0:
        return None

    if len(face_roi.shape) == 3:
        gray = cv2.cvtColor(face_roi, cv2.COLOR_BGR2GRAY)
    else:
        gray = face_roi

    gray = _adaptive_preprocess(gray)
    features = _extract_lbp_histogram_features(gray)
    target_dim = Config.FACE_EMBEDDING_DIMENSION
    if len(features) > target_dim:
        features = features[:target_dim]
    elif len(features) < target_dim:
        features.extend([0.0] * (target_dim - len(features)))
    return [round(float(x), 6) for x in _normalize_vector(features)]


_UNIFORM_PATTERNS = frozenset({
    0, 1, 2, 3, 4, 6, 7, 8, 12, 14, 15, 16, 24, 28, 30, 31,
    32, 48, 56, 60, 63, 64, 96, 112, 120, 126, 127, 128, 129,
    131, 135, 143, 159, 191, 192, 193, 195, 199, 207, 223, 224,
    225, 227, 231, 239, 240, 241, 243, 247, 248, 249, 251, 252,
    253, 254, 255
})
_UNIFORM_LUT = np.full(256, 58, dtype=np.uint8)
_next = 0
for _p in sorted(_UNIFORM_PATTERNS):
    _UNIFORM_LUT[_p] = _next
    _next += 1


def _compute_lbp(gray_img):
    h, w = gray_img.shape
    if h < 3 or w < 3:
        return np.zeros_like(gray_img, dtype=np.uint8)

    center = gray_img[1:-1, 1:-1].astype(np.int16)

    offsets = [
        (-1, -1), (0, -1), (1, -1),
        (-1,  0),          (1,  0),
        (-1,  1), (0,  1), (1,  1)
    ]
    code = np.zeros((h - 2, w - 2), dtype=np.uint8)
    for i, (dy, dx) in enumerate(offsets):
        neighbor = gray_img[1 + dy : h - 1 + dy, 1 + dx : w - 1 + dx]
        code |= ((neighbor >= center).astype(np.uint8) << i)

    lbp = np.zeros_like(gray_img, dtype=np.uint8)
    lbp[1:-1, 1:-1] = _UNIFORM_LUT[code]
    return lbp


def recognize_face(image_data: str, known_features_list: list) -> dict:
    """识别人脸身份"""
    
    current_features = extract_face_features(image_data)
    if current_features is None:
        return {'matched': False, 'error': '未检测到人脸'}

    return recognize_face_from_features(current_features, known_features_list)


def process_frame_for_monitoring(image_base64, students_data: list = None, monitor_session_id=None) -> dict:
    """
    处理监控帧 - 完整的人物识别与状态分析
    返回每个检测到的人物的: 姓名、状态、专注度、跟踪框
    优化版本：根据配置动态调整处理精度
    """
    _ensure_monitor_session(monitor_session_id)

    frame_start = time.perf_counter()

    process_frame_for_monitoring.last_frame_time = time.perf_counter()
    last_proc_ms = float(getattr(process_frame_for_monitoring, 'last_processing_ms', 0.0) or 0.0)

    cpu_percent, memory_percent = _get_system_load()

    high_load = (cpu_percent > Config.VISION_HIGH_LOAD_CPU_THRESHOLD or
                 memory_percent > Config.VISION_HIGH_LOAD_MEMORY_THRESHOLD
                 or last_proc_ms >= 1800.0)
    medium_load = (cpu_percent > Config.VISION_MEDIUM_LOAD_CPU_THRESHOLD or
                   memory_percent > Config.VISION_MEDIUM_LOAD_MEMORY_THRESHOLD)

    pose_imgsz = int(Config.VISION_POSE_IMGSZ)
    pose_conf = float(Config.VISION_POSE_CONF)
    if high_load:
        pose_conf = 0.35
        pose_imgsz = 640
    elif medium_load:
        pose_conf = 0.25
        pose_imgsz = 800

    default_stats = {
        'headDownRate': 0.0,
        'headUpRate': 0.0,
        'eyesClosedRate': 0.0,
        'turningHeadRate': 0.0,
    }

    image = decode_payload_bgr(image_base64)
    if image is None:
        return {
            'faces': [],
            'totalFaces': 0,
            'avgAttentionScore': 0,
            'error': '无法解码图像',
            'processingTimeMs': 0,
            **default_stats
        }

    _clear_yunet_frame_cache()

    frame_quality = {'acceptable': True, 'reason': 'ok', 'metrics': {}}
    if bool(getattr(Config, 'MONITOR_FRAME_QUALITY_ENABLED', True)):
        frame_quality = assess_monitor_frame(image)
    if not frame_quality.get('acceptable', True):
        reason = str(frame_quality.get('reason', 'invalid'))
        logger.info('[Monitor] 跳过无效帧: %s metrics=%s', reason, frame_quality.get('metrics'))
        process_frame_for_monitoring.last_nonempty_ts = 0.0
        process_frame_for_monitoring.last_result = _empty_monitor_result(
            elapsed_ms=(time.perf_counter() - frame_start) * 1000,
            frame_quality=frame_quality,
            high_load=high_load,
        )
        return process_frame_for_monitoring.last_result

    if not _init_cascades():
        logger.warning("[Monitor] 级联分类器未初始化，尝试重新初始化...")
        if not _init_cascades():
            logger.error("[Monitor] 级联分类器初始化失败，无法进行人脸检测")
            return {
                'faces': [],
                'totalFaces': 0,
                'avgAttentionScore': 0,
                'error': '级联分类器未初始化',
                'processingTimeMs': round((time.perf_counter() - frame_start) * 1000, 1),
                **default_stats
            }

    # 方案 A：YOLO11n-pose 单路（人体框 + 关键点）；高负载时跳过以保帧率
    scene_persons = []
    pose_info = {'ready': False, 'persons': []}

    behavior_det_frame = {'ready': False, 'detections': []}
    if not high_load and _beh_det.is_enabled():
        behavior_det_frame = _beh_det.detect_frame(image, high_load=high_load)

    if not high_load:
        pose_info = _analyze_pose_keypoints(
            image,
            imgsz=pose_imgsz,
            conf=pose_conf,
            iou=float(Config.VISION_POSE_IOU),
        )
        if pose_info.get('ready'):
            scene_persons = pose_info.get('persons', [])

    face_candidates = _collect_monitor_face_boxes(image, high_load=high_load)
    faces_raw_tuples = [
        (c['x'], c['y'], c['width'], c['height']) for c in face_candidates
    ]
    faces_stabilized = _apply_temporal_single_person_stabilization(faces_raw_tuples)
    # region agent log
    _debug_log('monitor_face_detection_counts', {
        'detectedCount': len(face_candidates),
        'afterStabilizationCount': len(faces_stabilized),
        'imageW': int(image.shape[1]),
        'imageH': int(image.shape[0]),
    }, 'H-A')
    # endregion

    logger.info(
        '[Monitor] 候选人脸 %d（稳定后 %d），图像 %dx%d',
        len(face_candidates),
        len(faces_stabilized),
        image.shape[1],
        image.shape[0],
    )

    faces = []
    multi_face_scene = len(faces_stabilized) >= 2
    ih, iw = image.shape[:2]
    for (x, y, w, h) in faces_stabilized:
        relaxed_face = multi_face_scene or (
            max(w, h) < int(_calibration.get('monitor_min_face_px', 52)) * 1.15
            or (w * h) / max(1.0, ih * iw) < float(_calibration.get('monitor_min_face_area_ratio', 0.01)) * 1.4
        )
        if not _is_viable_monitor_face(w, h, image.shape, relaxed=relaxed_face or multi_face_scene):
            continue
        meta = _match_candidate_meta(face_candidates, (x, y, w, h))
        yunet_c = meta.get('yunet_confidence') if meta else None
        has_lm = bool(meta.get('has_landmarks')) if meta else False
        check = validate_face_detection(
            image,
            (x, y, w, h),
            yunet_confidence=yunet_c,
            has_landmarks=has_lm,
            relaxed=relaxed_face,
        )
        if not check.get('valid'):
            continue
        if yunet_c is not None:
            confidence = float(yunet_c)
        else:
            confidence = min(0.75, 0.45 + (w * h) / (image.shape[0] * image.shape[1]) * 4)
        faces.append({
            'x': int(x), 'y': int(y), 'width': int(w), 'height': int(h),
            'confidence': round(confidence, 4),
        })
    # region agent log
    if len(faces_stabilized) != len(faces):
        _debug_log('monitor_face_quality_filter', {
            'beforeCount': len(faces_stabilized),
            'afterCount': len(faces),
        }, 'H-G')
    # endregion
    
    known_features_list = []
    known_students_info = []
    
    if students_data:
        valid_ids = set()
        for stu in students_data:
            feat = stu.get('face_features')
            if not feat:
                continue
            if isinstance(feat, (bytearray, memoryview)):
                try:
                    feat = bytes(feat)
                except Exception:
                    continue
            if isinstance(feat, bytes):
                try:
                    feat = feat.decode('utf-8')
                except Exception:
                    continue
            if isinstance(feat, str) and feat.strip():
                sid = str(stu.get('id', ''))
                if sid:
                    valid_ids.add(sid)
                known_features_list.append(feat)
                known_students_info.append({
                    'id': sid,
                    'name': stu.get('real_name', ''),
                    'student_number': stu.get('student_number', '')
                })
        # Prevent stale cross-class identity contamination.
        if len(valid_ids) > 0:
            for sid in list(_student_reid_bank.keys()):
                if sid not in valid_ids:
                    _student_reid_bank.pop(sid, None)
            for sid in list(_student_spatial_anchor.keys()):
                if sid not in valid_ids:
                    _student_spatial_anchor.pop(sid, None)
    _debug_log('monitor_students_templates_ready', {
        'studentsDataCount': len(students_data or []),
        'knownFeaturesCount': len(known_features_list),
        'knownStudentNames': [s.get('name', '') for s in known_students_info],
        'knownStudentInfoCount': len(known_students_info),
        'reidBankCount': len(_student_reid_bank),
        'spatialAnchorCount': len(_student_spatial_anchor),
    }, 'H-E')
    
    results = []
    total_attention = 0
    high_count = medium_count = low_count = 0
    frame_assigned_indices = set()
    frame_assigned_student_ids = set()
    monitor_match_threshold = None
    if len(known_features_list) > 1:
        monitor_match_threshold = min(
            0.58,
            _recognition_threshold_for_dim(Config.FACE_EMBEDDING_DIMENSION) + 0.14,
        )
    
    now_ts = time.perf_counter()
    frame_no = int(getattr(process_frame_for_monitoring, 'frame_no', 0)) + 1
    process_frame_for_monitoring.frame_no = frame_no
    fast_boot = _in_fast_identity_bootstrap(now_ts)
    # 开监控前 3s：每帧都做身份识别，尽快显示姓名
    if fast_boot:
        recog_stride = max(1, int(getattr(Config, 'FACE_MONITOR_RECOG_STRIDE_BOOTSTRAP', 1)))
    elif len(faces) >= 2:
        recog_stride = 1
    elif high_load:
        recog_stride = 4
    elif medium_load:
        recog_stride = 3
    else:
        recog_stride = 2
    faces = sorted(faces, key=lambda f: int(f.get('x', 0)))
    face_bboxes_pre = [
        (int(f['x']), int(f['y']), int(f['width']), int(f['height'])) for f in faces
    ]
    match_thr = float(_calibration.get('track_match_score', 0.32))
    face_to_tid, _state_tracker['next_id'] = assign_tracks_exclusive(
        face_bboxes_pre,
        _state_tracker['tracks'],
        int(_state_tracker['next_id']),
        now_ts,
        track_ttl_sec=float(_calibration.get('track_ttl_sec', 8.0)),
        match_thr=match_thr,
    )

    for face_idx, face_box in enumerate(faces):
        x, y, w, h = face_box['x'], face_box['y'], face_box['width'], face_box['height']
        pad_w = int(w * 0.2)
        pad_h = int(h * 0.2)
        x1, y1 = max(0, x), max(0, y)
        x2, y2 = min(image.shape[1], x+w), min(image.shape[0], y+h)
        
        face_region = image[y1:y2, x1:x2]
        if face_region.size == 0:
            continue
        face_gray_q = cv2.cvtColor(face_region, cv2.COLOR_BGR2GRAY) if len(face_region.shape) == 3 else face_region
        face_blur = float(cv2.Laplacian(face_gray_q, cv2.CV_64F).var()) if face_gray_q.size > 0 else 0.0
        face_area_ratio = float((w * h) / max(1.0, image.shape[0] * image.shape[1]))
        blur_thr = float(_calibration.get('min_face_blur', 65.0))
        area_thr = float(_calibration.get('min_face_area_ratio', 0.0045))
        if fast_boot:
            blur_thr *= 0.72
            area_thr *= 0.75
        else:
            # 监控中低头/写字时拉普拉斯模糊度常偏低，略放宽以免无法比对
            blur_thr = min(blur_thr, 48.0)
        allow_identity_match = (face_blur >= blur_thr and face_area_ratio >= area_thr)
        identity_reject_reasons = []
        if not known_features_list:
            identity_reject_reasons.append('template_missing')
        if face_blur < float(_calibration.get('min_face_blur', 65.0)):
            identity_reject_reasons.append('low_blur')
        if face_area_ratio < float(_calibration.get('min_face_area_ratio', 0.0045)):
            identity_reject_reasons.append('small_face')
        
        preset_track_id = face_to_tid.get(face_idx)
        person_match_early = _find_person_for_face((x, y, w, h), scene_persons)
        _kp_early = person_match_early.get('keypoints', []) if person_match_early else []
        pitch_deg, yaw_deg, _roll_deg = estimate_head_pose_degrees(_kp_early)
        pose_flags = _pose_behavior_flags(
            person_match_early['bbox'] if person_match_early else (x, y, w, h),
            _kp_early,
            keypoint_confidences=person_match_early.get('keypoint_confidences', []) if person_match_early else [],
            pose_confidence=person_match_early.get('pose_confidence', 0.0) if person_match_early else 0.0,
        )
        person_bbox_early = tuple(person_match_early['bbox']) if person_match_early else None
        if person_bbox_early and not face_center_inside_person(
            (x, y, w, h),
            person_bbox_early,
            min_iou=float(getattr(Config, 'VISION_POSE_FACE_PERSON_MIN_IOU', 0.12)),
        ):
            person_match_early = None
            person_bbox_early = None
        det_person_bbox = person_bbox_early if person_bbox_early else (x, y, w, h)
        det_flags = _beh_det.match_detections_to_person(
            det_person_bbox,
            behavior_det_frame.get('detections', []),
            face_bbox=(x, y, w, h),
        )
        pose_flags = _beh_det.merge_into_pose_flags(pose_flags, det_flags)
        if det_flags.get('headDownDetect'):
            pose_flags['headDownDetect'] = True
        face_rel_y = _face_rel_y_in_person(
            (x, y, w, h),
            tuple(person_match_early['bbox']) if person_match_early else None,
        )

        attention_result = analyze_attention_state(
            face_region,
            image,
            face_box,
            cascade_eye=_cascade_eye,
            pitch_deg=pitch_deg,
            yaw_deg=yaw_deg,
            pose_flags=pose_flags,
            face_rel_y_in_person=face_rel_y,
        )
        pose_flags['eyesNotDetectable'] = bool(attention_result.get('eyesNotDetectable'))
        pose_flags['eyesObscured'] = bool(
            attention_result.get('eyesObscured')
            or (attention_result.get('details') or {}).get('eyesObscured')
        )
        aspect_ratio = attention_result.get('aspectRatio')
        geo_head_down_raw = infer_head_down_from_face_geometry(
            aspect_ratio=aspect_ratio,
            pitch_deg=pitch_deg,
            face_rel_y_in_person=face_rel_y,
            face_bbox=(x, y, w, h),
            image_shape=image.shape[:2],
        )
        geo_head_down = apply_pose_first_head_down_gate(
            bool(geo_head_down_raw),
            pitch_deg=pitch_deg,
            pose_flags=pose_flags,
        )
        pose_flags['geoHeadDown'] = geo_head_down
        pose_flags['faceBbox'] = (x, y, w, h)
        pose_flags['imageShape'] = image.shape[:2]

        raw_state = attention_result['state']
        attention_score = attention_result['attentionScore']
        if geo_head_down:
            raw_state = 'head_down'
            cap_hd = float(getattr(Config, 'HEAD_POSE_SCORE_HEAD_DOWN', 6.2))
            attention_score = min(float(attention_score), cap_hd)

        raw_state = reconcile_head_state(
            raw_state,
            pitch_deg=pitch_deg,
            pose_flags=pose_flags,
            aspect_ratio=aspect_ratio,
            face_rel_y_in_person=face_rel_y,
        )
        stable = _stabilize_face_state(
            (x, y, w, h),
            raw_state,
            attention_score,
            attention_result.get('eyeStatus', 'open'),
            now_ts,
            track_id=preset_track_id,
        )
        sx, sy, sw, sh = stable['bbox']
        state = stable['state']
        attention_score = stable['attention_score']
        person_match = person_match_early or _find_person_for_face((sx, sy, sw, sh), scene_persons)
        prelim_ctx = _update_behavior_context(
            stable.get('track_id'),
            state,
            (sx, sy, sw, sh),
            person_match['bbox'] if person_match else None,
            image,
            now_ts,
            pose_flags=pose_flags,
            keypoints=_kp_early,
            pitch_deg=pitch_deg,
            aspect_ratio=aspect_ratio,
            face_rel_y_in_person=face_rel_y,
            eye_closed=(attention_result.get('eyeStatus') == 'both_closed'),
        )

        attention_source = 'heuristic'
        behavior_cls = None
        behavior_cls_conf = None
        track_id = stable.get('track_id')
        tr_behavior = _state_tracker['tracks'].get(track_id) if track_id is not None else None
        if track_id is not None and _attn_cls.is_enabled():
            person_bbox_tuple = tuple(person_match['bbox']) if person_match else None
            if person_bbox_tuple and not face_center_inside_person(
                (sx, sy, sw, sh),
                person_bbox_tuple,
                min_iou=float(getattr(Config, 'VISION_POSE_FACE_PERSON_MIN_IOU', 0.12)),
            ):
                person_bbox_tuple = None
            cls_result = _attn_cls.classify_track_roi(
                image,
                int(track_id),
                (sx, sy, sw, sh),
                person_bbox_tuple,
                now_ts,
                writing_active=bool(prelim_ctx.get('writingActive')),
                sleeping_on_desk=bool(prelim_ctx.get('sleepingOnDesk')),
                hand_raised=bool(prelim_ctx.get('handRaised')),
                high_load=high_load,
                frame_no=frame_no,
            )
            if cls_result:
                blend = classifier_blend_weight(
                    float(getattr(Config, 'ATTENTION_CLS_BLEND_WEIGHT', 1.0)),
                    pose_flags=pose_flags,
                    geo_head_down=geo_head_down,
                    head_down_state=(state == 'head_down'),
                )
                # 3 秒窗内 αᵢ 加权融合分（classifier 缓冲），作为展示分基准
                cls_score = float(cls_result['attention_score'])
                if blend >= 0.99:
                    attention_score = cls_score
                else:
                    attention_score = round(
                        blend * cls_score + (1.0 - blend) * float(attention_score),
                        2,
                    )
                if blend >= 0.5 and not (geo_head_down or state == 'head_down'):
                    state = cls_result.get('state_type', state)
                behavior_cls = cls_result.get('behavior_cls')
                if geo_head_down or state == 'head_down':
                    if behavior_cls in (None, '认真听课', '其他行为'):
                        behavior_cls = '低头不看黑板'
                    state = 'head_down'
                behavior_cls_conf = cls_result.get('behavior_cls_conf')
                attention_source = cls_result.get('attention_source', 'classifier')

        prev_state = state
        state = reconcile_head_state(
            state,
            behavior_cls=behavior_cls,
            pitch_deg=pitch_deg,
            pose_flags=pose_flags,
            aspect_ratio=aspect_ratio,
            face_rel_y_in_person=face_rel_y,
        )
        chat_evidence = chat_side_frame_evidence(
            behavior_cls=behavior_cls,
            state_type=state,
            yaw_deg=yaw_deg,
            pose_flags=pose_flags,
            det_flags=det_flags,
        )
        if chat_evidence:
            state = resolve_chat_state_from_evidence(
                yaw_deg=yaw_deg,
                chat_evidence=True,
                current_state=state,
            )
            if behavior_cls in (None, '认真听课', '其他行为'):
                behavior_cls = '左右聊天'
                if behavior_cls_conf is None:
                    behavior_cls_conf = 0.72
        elif behavior_cls == '左右聊天' and not chat_evidence:
            behavior_cls = '其他行为'
        if state == 'looking_forward' and prev_state == 'head_down':
            attention_score = max(
                float(attention_score),
                float(getattr(Config, 'HEAD_POSE_SCORE_FORWARD', 9.0)) * 0.92,
            )

        stable_eye = stable.get('eye_status', attention_result.get('eyeStatus', 'open'))
        if not geo_head_down and state != 'head_down':
            attention_score = apply_eye_status_adjustment(attention_score, stable_eye)
        elif geo_head_down or state == 'head_down':
            cap_hd = float(getattr(Config, 'ATTENTION_SCORE_CAP_HEAD_DOWN', 6.4))
            attention_score = min(float(attention_score), cap_hd)

        _kp = person_match.get('keypoints', []) if person_match else _kp_early

        behavior_ctx = _update_behavior_context(
            stable.get('track_id'),
            state,
            (sx, sy, sw, sh),
            person_match['bbox'] if person_match else None,
            image,
            now_ts,
            pose_flags=pose_flags,
            keypoints=_kp,
            pitch_deg=pitch_deg,
            aspect_ratio=aspect_ratio,
            face_rel_y_in_person=face_rel_y,
            eye_closed=(stable_eye == 'both_closed'),
        )

        writing_confirmed = bool(behavior_ctx.get('writingConfirmed'))
        writing_info = behavior_ctx.get('writingInfo') or {}

        eyes_not_detectable = bool(attention_result.get('eyesNotDetectable'))

        head_down_evidence = head_down_timer_evidence(
            pitch_deg=pitch_deg,
            pose_flags=pose_flags,
            aspect_ratio=aspect_ratio,
            face_rel_y_in_person=face_rel_y,
            eyes_not_detectable=eyes_not_detectable,
            eyes_obscured=bool(pose_flags.get('eyesObscured')),
            face_bbox=(sx, sy, sw, sh),
            image_shape=image.shape[:2],
            geo_head_down=geo_head_down,
        )
        chat_side_now = chat_side_frame_evidence(
            behavior_cls=behavior_cls,
            state_type=state,
            yaw_deg=yaw_deg,
            pose_flags=pose_flags,
            det_flags=det_flags,
        )
        phone_frame = phone_near_person(pose_flags)
        if bool(getattr(Config, 'BEHAVIOR_REQUIRE_PHONE_FOR_PHONE', True)) and not phone_frame:
            phone_frame = False
        head_xy = None
        if _kp and len(_kp) > 0:
            try:
                head_xy = (float(_kp[0][0]), float(_kp[0][1]))
            except (TypeError, ValueError, IndexError):
                head_xy = None

        timer_info = update_behavior_timers(
            stable.get('track_id'),
            now_ts,
            head_down=head_down_evidence and not writing_confirmed,
            eye_closed=(stable_eye == 'both_closed'),
            chat_side=chat_side_now and not writing_confirmed and not behavior_ctx.get('handRaised'),
            phone_use=phone_frame and not writing_confirmed and not behavior_ctx.get('handRaised'),
            head_xy=head_xy,
        )
        phone_use_confirmed = bool(timer_info.get('phone_use_confirmed'))

        base_score_for_breakdown = round(float(attention_score), 2)

        if timer_info.get('long_eye_closed'):
            attention_score = min(
                float(attention_score),
                float(getattr(Config, 'ATTENTION_EYE_CLOSED_CAP', 3.5)),
            )
        if (
            timer_info.get('chat_side_confirmed')
            or behavior_cls == '左右聊天'
            or state in ('looking_left', 'looking_right')
        ) and not writing_confirmed:
            chat_penalty = abs(float(getattr(Config, 'ATTENTION_ALPHA_CHAT', -2.2))) * 0.55
            attention_score = max(0.0, float(attention_score) - chat_penalty)
        if phone_use_confirmed and not writing_confirmed:
            cap_phone = float(getattr(Config, 'ATTENTION_SCORE_CAP_PHONE', 4.5))
            attention_score = min(float(attention_score), cap_phone)
            if behavior_cls in (None, '认真听课', '其他行为'):
                behavior_cls = '玩手机'
        if timer_info.get('stillness_confirmed') and not writing_confirmed:
            attention_score = min(
                float(attention_score),
                float(getattr(Config, 'MEDIUM_ATTENTION_MIN', 3.5)) + 0.5,
            )
        if behavior_ctx.get('handRaised'):
            attention_score = min(
                10.0,
                float(attention_score) + float(getattr(Config, 'ATTENTION_BOOST_HAND_RAISE', 0.5)),
            )
        if writing_confirmed:
            attention_score = max(
                float(attention_score),
                float(getattr(Config, 'WRITING_SCORE_FLOOR', 7.0)),
            )

        pre_level = attention_level_from_score(attention_score)
        coherent = harmonize_monitor_output(
            state_type=state,
            attention_score=attention_score,
            attention_level=pre_level,
            behavior_cls=behavior_cls,
            behavior_cls_conf=behavior_cls_conf,
            pitch_deg=pitch_deg,
            pose_flags={
                **pose_flags,
                'faceBbox': (sx, sy, sw, sh),
                'imageShape': image.shape[:2],
                'geoHeadDown': geo_head_down or head_down_evidence,
            },
            aspect_ratio=aspect_ratio,
            face_rel_y_in_person=face_rel_y,
            writing_confirmed=writing_confirmed,
            long_head_down=bool(timer_info.get('long_head_down')),
            long_eye_closed=bool(timer_info.get('long_eye_closed')),
            chat_side_confirmed=bool(timer_info.get('chat_side_confirmed')),
            phone_use_confirmed=phone_use_confirmed,
            stillness_confirmed=bool(timer_info.get('stillness_confirmed')),
        )
        state = coherent['state_type']
        attention_score = coherent['attention_score']
        level = coherent['attention_level']
        behavior_cls = coherent['behavior_cls']
        posture_type = coherent['posture_type']
        head_orientation = coherent['head_orientation']

        if tr_behavior is not None:
            switch_ratio = float(getattr(Config, 'VISION_BEHAVIOR_SWITCH_RATIO', 0.55))
            behavior_cls, behavior_cls_conf = stabilize_behavior_label(
                tr_behavior,
                behavior_cls,
                behavior_cls_conf,
                switch_ratio=switch_ratio,
            )
            locked_state = tr_behavior.get('state_locked')
            if behavior_cls == '左右聊天' and locked_state in ('looking_forward', 'head_up', None):
                side = resolve_side_state_from_yaw(yaw_deg)
                if side:
                    state = side
                    tr_behavior['state_locked'] = side
            elif behavior_cls == '低头不看黑板' or geo_head_down or state == 'head_down':
                state = 'head_down'
                tr_behavior['state_locked'] = 'head_down'
                head_orientation = '低头'
                if behavior_cls in (None, '认真听课', '其他行为'):
                    behavior_cls = '低头不看黑板'
            elif state in ('head_down',) or raw_state == 'head_down' or geo_head_down:
                if behavior_cls is None:
                    behavior_cls = '低头不看黑板'
                head_orientation = '低头'

        attention_score, level = finalize_attention(attention_score)

        primary_reason = resolve_primary_reason(
            writing_confirmed=writing_confirmed,
            hand_raised=bool(behavior_ctx.get('handRaised')),
            long_head_down=bool(timer_info.get('long_head_down')),
            long_eye_closed=bool(timer_info.get('long_eye_closed')),
            chat_side_confirmed=bool(timer_info.get('chat_side_confirmed')),
            phone_use_confirmed=phone_use_confirmed,
            stillness_confirmed=bool(timer_info.get('stillness_confirmed')),
            head_orientation=head_orientation,
            behavior_cls=behavior_cls,
        )
        score_breakdown = build_score_breakdown(
            base_score=base_score_for_breakdown,
            final_score=attention_score,
            attention_level=level,
            primary_reason=primary_reason,
            writing_confirmed=writing_confirmed,
            hand_raised=bool(behavior_ctx.get('handRaised')),
            long_head_down=bool(timer_info.get('long_head_down')),
            long_eye_closed=bool(timer_info.get('long_eye_closed')),
            chat_side_confirmed=bool(timer_info.get('chat_side_confirmed')),
            phone_use_confirmed=phone_use_confirmed,
            stillness_confirmed=bool(timer_info.get('stillness_confirmed')),
            eye_status=stable_eye,
            head_orientation=head_orientation,
            behavior_cls=behavior_cls,
            attention_source=attention_source,
            timer_info=timer_info,
            writing_info=writing_info,
        )

        if level == 'high':
            high_count += 1
        elif level == 'medium':
            medium_count += 1
        else:
            low_count += 1

        total_attention += attention_score
        
        student_info = None
        is_registered = False
        track_id = stable.get('track_id')
        candidate_student = None
        candidate_conf = 0.0
        
        face_recog_id = None
        reid_id = None
        if known_features_list and allow_identity_match:
            # 为比对提取特征时加入 padding，减少裁剪过紧导致的特征偏移
            rx1 = max(0, x - pad_w)
            ry1 = max(0, y - pad_h)
            rx2 = min(image.shape[1], x + w + pad_w)
            ry2 = min(image.shape[0], y + h + pad_h)

            tr = _state_tracker['tracks'].get(track_id) if track_id is not None else None
            cache = tr.get('identity_cache') if tr else None
            cache_keep = float(_calibration.get('cache_keep_sec', 4.5))
            has_fresh_cache = bool(cache and (now_ts - cache.get('ts', 0.0)) <= cache_keep)
            do_full_recognition = (
                fast_boot
                or (frame_no % recog_stride == 0)
                or (not has_fresh_cache)
            )

            if do_full_recognition:
                recog_roi = image[ry1:ry2, rx1:rx2]
                current_features = extract_face_features_from_roi(recog_roi, image, (x, y, w, h))
                margin_floor = None
                if len(faces) >= 2 and len(known_features_list) >= 2:
                    margin_floor = float(getattr(Config, 'MONITOR_IDENTITY_MIN_MARGIN_MULTI', 0.035))
                recog_result = recognize_face_from_features(
                    current_features,
                    known_features_list,
                    exclude_indices=frame_assigned_indices,
                    distance_threshold=monitor_match_threshold,
                    min_margin_floor=margin_floor,
                )

                if recog_result.get('matched') and recog_result.get('matchIndex', -1) >= 0:
                    mi = recog_result['matchIndex']
                    frame_assigned_indices.add(mi)
                    if mi < len(known_students_info):
                        candidate_student = known_students_info[mi]
                        candidate_conf = float(recog_result.get('confidence', 0.0))
                        face_recog_id = str(candidate_student.get('id', ''))
                        live_gate = float(_calibration.get('live_face_conf_gate', 0.18))
                        if fast_boot:
                            live_gate = min(live_gate, 0.12)
                        live_gate = min(live_gate, float(_calibration.get('min_match_confidence', 0.06)))
                        if tr is not None:
                            tr['identity_cache'] = {
                                'student': candidate_student,
                                'ts': now_ts,
                                'distance': recog_result.get('distance'),
                                'confidence': recog_result.get('confidence', 0.0),
                            }
                            if person_match is not None and candidate_conf >= float(_calibration.get('reid_update_min_conf', 0.18)):
                                tr['reid_embedding'] = _extract_reid_embedding(image, person_match['bbox'])
                                _update_student_reid_bank(candidate_student['id'], tr['reid_embedding'])
                else:
                    reject_reason = str(recog_result.get('rejectReason') or '')
                    if reject_reason:
                        identity_reject_reasons.append(reject_reason)
                _debug_log('monitor_face_recognition_attempt', {
                    'frameNo': frame_no,
                    'trackId': track_id,
                    'bbox': [int(x), int(y), int(w), int(h)],
                    'allowIdentityMatch': bool(allow_identity_match),
                    'doFullRecognition': bool(do_full_recognition),
                    'faceBlur': round(float(face_blur), 2),
                    'faceAreaRatio': round(float(face_area_ratio), 6),
                    'faceMatched': bool(recog_result.get('matched')),
                    'matchIndex': int(recog_result.get('matchIndex', -1)),
                    'matchedName': (
                        known_students_info[recog_result['matchIndex']].get('name')
                        if recog_result.get('matched') and 0 <= recog_result.get('matchIndex', -1) < len(known_students_info)
                        else None
                    ),
                    'rejectReason': recog_result.get('rejectReason'),
                    'distance': recog_result.get('distance'),
                    'distanceMargin': recog_result.get('distanceMargin'),
                    'confidence': recog_result.get('confidence'),
                }, 'H-B')

        if track_id is not None:
            tr = _state_tracker['tracks'].get(track_id)
            if tr is not None:
                tr['track_id'] = track_id
                _bootstrap_track_identity(
                    tr, (sx, sy, sw, sh), image.shape, now_ts,
                    exclude_student_ids=frame_assigned_student_ids,
                    multi_face_scene=(len(faces) >= 2),
                )
            cache = tr.get('identity_cache') if tr else None
            cache_keep_sec = float(_calibration.get('cache_keep_sec', 4.5))
            if candidate_student is None and cache and (now_ts - cache.get('ts', 0.0)) <= cache_keep_sec:
                cached_student = cache.get('student')
                cached_sid = _student_id_str(cached_student)
                if cached_student and cached_sid not in frame_assigned_student_ids:
                    candidate_student = cached_student
                    candidate_conf = max(candidate_conf, float(cache.get('confidence', 0.0)))
            if candidate_student is None and person_match is not None:
                reid_vec = _extract_reid_embedding(image, person_match['bbox'])
                reid_hit = _match_student_by_reid(reid_vec)
                if reid_hit:
                    sid = str(reid_hit['studentId'])
                    if sid not in frame_assigned_student_ids:
                        reid_id = sid
                        for info in known_students_info:
                            if str(info.get('id')) == sid:
                                candidate_student = info
                                candidate_conf = max(candidate_conf, float(reid_hit.get('similarity', 0.0)) * 0.6)
                                break
                        if candidate_student is not None and tr is not None:
                            tr['identity_cache'] = {
                                'student': candidate_student,
                                'ts': now_ts,
                                'distance': None,
                                'confidence': min(0.92, reid_hit['similarity']),
                            }
            if candidate_student is None:
                slot_stu, slot_conf = _lookup_spatial_identity(
                    (sx, sy, sw, sh), image.shape, now_ts,
                    exclude_student_ids=frame_assigned_student_ids,
                )
                if slot_stu is not None:
                    candidate_student = slot_stu
                    candidate_conf = max(candidate_conf, slot_conf)
                    if tr is not None and tr.get('identity_cache') is None:
                        tr['identity_cache'] = {
                            'student': slot_stu,
                            'ts': now_ts,
                            'distance': None,
                            'confidence': max(0.12, slot_conf),
                        }
            cand_sid = _student_id_str(candidate_student)
            if candidate_student is not None and cand_sid in frame_assigned_student_ids:
                identity_reject_reasons.append('duplicate_student_in_frame')
                # region agent log
                _debug_log('monitor_duplicate_student_blocked', {
                    'frameNo': frame_no,
                    'trackId': track_id,
                    'blockedStudentId': cand_sid,
                    'blockedStudentName': candidate_student.get('name'),
                    'assignedStudentIds': sorted(frame_assigned_student_ids),
                    'source': 'pre_stabilize_candidate',
                }, 'H-H')
                # endregion
                candidate_student = None
                candidate_conf = 0.0
            if (
                int(_calibration.get('face_reid_consistency_required', 1)) == 1
                and face_recog_id is not None
                and reid_id is not None
                and face_recog_id != reid_id
            ):
                conflict_state = tr.get('identity_conflict') if tr else None
                if not isinstance(conflict_state, dict):
                    conflict_state = {'streak': 0}
                conflict_state['streak'] = int(conflict_state.get('streak', 0)) + 1
                if tr is not None:
                    tr['identity_conflict'] = conflict_state
                _debug_log('monitor_face_reid_conflict_drop', {
                    'frameNo': frame_no,
                    'trackId': track_id,
                    'faceRecogId': face_recog_id,
                    'reidId': reid_id,
                    'candidateConfBeforeDrop': round(float(candidate_conf), 4),
                    'conflictStreak': int(conflict_state.get('streak', 1)),
                }, 'H3')
                identity_reject_reasons.append('reid_conflict')
                # Soften one-shot rejection: degrade confidence first, only drop after repeated conflicts.
                candidate_conf *= 0.45
                if int(conflict_state.get('streak', 1)) >= 3 or candidate_conf < 0.06:
                    candidate_student = None
                    candidate_conf = 0.0
            elif tr is not None and isinstance(tr.get('identity_conflict'), dict):
                tr['identity_conflict']['streak'] = 0
            student_info = _stabilize_identity_for_track(
                track_id,
                candidate_student,
                candidate_conf,
                now_ts,
                face_bbox=(sx, sy, sw, sh),
                image_shape=image.shape,
                current_state=raw_state
            )
            final_sid = _student_id_str(student_info)
            if student_info is not None and final_sid in frame_assigned_student_ids:
                identity_reject_reasons.append('duplicate_confirmed_in_frame')
                # region agent log
                _debug_log('monitor_duplicate_student_blocked', {
                    'frameNo': frame_no,
                    'trackId': track_id,
                    'blockedStudentId': final_sid,
                    'blockedStudentName': student_info.get('name'),
                    'assignedStudentIds': sorted(frame_assigned_student_ids),
                    'source': 'post_stabilize_confirmed',
                }, 'H-H')
                # endregion
                student_info = None
            is_registered = student_info is not None
            if student_info is not None:
                frame_assigned_student_ids.add(final_sid)
                _update_spatial_identity(
                    (sx, sy, sw, sh),
                    image.shape,
                    student_info,
                    max(candidate_conf, float(_calibration.get('min_match_confidence', 0.06))),
                    now_ts,
                )
        else:
            student_info = candidate_student
            is_registered = student_info is not None
        if student_info is None and len(identity_reject_reasons) == 0:
            identity_reject_reasons.append('unknown')
        _debug_log('monitor_face_identity_decision', {
            'frameNo': frame_no,
            'trackId': track_id,
            'bbox': [int(sx), int(sy), int(sw), int(sh)],
            'allowIdentityMatch': bool(allow_identity_match),
            'isRegistered': bool(is_registered),
            'matchedName': student_info.get('name') if student_info else None,
            'hasMatchedStudent': bool(student_info is not None),
            'faceBlur': round(float(face_blur), 2),
            'faceAreaRatio': round(float(face_area_ratio), 6),
            'faceRecogId': face_recog_id,
            'reidId': reid_id,
            'candidateConf': round(float(candidate_conf), 4),
            'rejectReasons': identity_reject_reasons,
            'assignedStudentIds': sorted(frame_assigned_student_ids),
        }, 'H-C')
        
        if is_registered and student_info:
            sid_raw = student_info.get('id')
            try:
                sid_val = int(sid_raw)
            except (TypeError, ValueError):
                sid_val = sid_raw
            matched_student = {
                'id': sid_val,
                'name': student_info['name'],
                'student_number': student_info['student_number'],
            }
        else:
            matched_student = None

        identity_match_source = 'none'
        if matched_student:
            sid = str(matched_student['id'])
            fr = str(face_recog_id) if face_recog_id is not None else ''
            rid = str(reid_id) if reid_id is not None else ''
            if fr == sid:
                identity_match_source = 'face'
            elif rid == sid:
                identity_match_source = 'reid'
            else:
                identity_match_source = 'cache'

        expression_type = expression_type_from_eye_status(stable_eye)

        _pitch, _yaw, _roll = estimate_head_pose_degrees(_kp)

        results.append({
            'bbox': [int(sx), int(sy), int(sw), int(sh)],
            'confidence': round(face_box.get('confidence', 0.85), 3),
            'attention_score': attention_score,
            'attention_level': level,
            'state_type': state,
            'eye_status': stable_eye,
            'eye_count': attention_result.get('eyeCount', 0),
            'ear_avg': attention_result.get('details', {}).get('earAvg'),
            'ear_source': attention_result.get('details', {}).get('earSource'),
            'track_id': stable.get('track_id'),
            'expression_type': expression_type,
            'posture_type': posture_type,
            'head_orientation': head_orientation,
            'primary_reason': primary_reason,
            'score_breakdown': score_breakdown,
            'behavior_timers': timer_info,
            'writing_confirmed': writing_confirmed,
            'phone_use_confirmed': phone_use_confirmed,
            'pen_near': bool((pose_flags.get('behaviorDetect') or {}).get('penNear')),
            'phone_near': bool((pose_flags.get('behaviorDetect') or {}).get('phoneDetect')),
            'pose_reliable': bool(pose_flags.get('poseReliable')),
            'behavior_detections': det_flags.get('matched', []),
            'behavior_detect': pose_flags.get('behaviorDetect'),
            'behavior_cls': behavior_cls,
            'behavior_cls_conf': behavior_cls_conf,
            'attention_source': attention_source,
            'matched_student': matched_student,
            'identity_match_source': identity_match_source,
            'behavior': behavior_ctx,
            'person_bbox': person_match['bbox'] if person_match else None,
            'pose_keypoints': _kp,
            'pitch_deg': _pitch,
            'yaw_deg': _yaw,
            'roll_deg': _roll,
            'person_track_id': person_match.get('person_track_id') if person_match else None,
            'identity_quality': {
                'allow_match': bool(allow_identity_match),
                'face_blur': round(face_blur, 2),
                'face_area_ratio': round(face_area_ratio, 6),
                'reject_reasons': identity_reject_reasons,
            }
        })
    
    _attn_cls.prune_stale_fusion_buffers(now_ts)
    prune_stale_timers(now_ts)

    results = _dedupe_same_student_face_results(results)

    total = len(results) if results else 1
    elapsed_ms = (time.perf_counter() - frame_start) * 1000
    frame_rates = _compute_frame_classroom_rates(results)
    _update_classroom_stats_window(frame_rates, now_ts)
    
    result = {
        'faces': results[:Config.VISION_MAX_FACES_PER_FRAME],  # 限制每帧最大人脸数
        'totalFaces': len(results),
        'avgAttentionScore': round(total_attention / total, 2) if results else 0,
        'highAttentionRate': round(high_count / total * 100, 1) if results else 0,
        'mediumAttentionRate': round(medium_count / total * 100, 1) if results else 0,
        'lowAttentionRate': round(low_count / total * 100, 1) if results else 0,
        'headDownRate': frame_rates['head_down_rate'],
        'headUpRate': frame_rates['head_up_rate'],
        'eyesClosedRate': frame_rates['eyes_closed_rate'],
        'turningHeadRate': frame_rates['turning_head_rate'],
        'processingTimeMs': round(elapsed_ms, 1),
        'fpsOptimization': 'high_load' if high_load else 'normal',
        'skippedFrame': False,
        'attentionClassifier': _attn_cls.get_status(),
        'behaviorDetector': _beh_det.get_status(),
        'frameQuality': frame_quality,
        'cameraOccluded': False,
    }

    if results:
        process_frame_for_monitoring.last_nonempty_ts = now_ts
        process_frame_for_monitoring.last_result = result.copy()
    else:
        hold_sec = float(getattr(Config, 'MONITOR_RESULT_HOLD_SEC', 1.2))
        last = getattr(process_frame_for_monitoring, 'last_result', None)
        last_nonempty_ts = float(getattr(process_frame_for_monitoring, 'last_nonempty_ts', 0.0))
        last_fq = (last or {}).get('frameQuality') or {}
        last_was_ok = last_fq.get('acceptable', True) and not (last or {}).get('cameraOccluded')
        if (
            last
            and last_was_ok
            and last.get('faces')
            and (now_ts - last_nonempty_ts) <= hold_sec
        ):
            held = dict(last)
            held['processingTimeMs'] = round(elapsed_ms, 1)
            held['skippedFrame'] = True
            held['heldFromPrevious'] = True
            held['frameQuality'] = frame_quality
            held['cameraOccluded'] = False
            process_frame_for_monitoring.last_processing_ms = float(elapsed_ms)
            return held

    process_frame_for_monitoring.last_processing_ms = float(elapsed_ms)
    process_frame_for_monitoring.last_result = result.copy()

    return result


def _recognition_threshold_for_dim(feature_dim: int) -> float:
    """
    SFace 128D 应使用约 0.40 的余弦距离阈值。
    若 .env 仍保留旧 LBP 的 0.85，自动纠正，避免「距离总通过、区分度总失败」。
    """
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
) -> dict:
    """
    使用已提取的人脸特征向量进行比对（不再触发级联检测）。
    对 L2 归一化向量使用余弦距离，比欧氏距离更稳定。
    多模板取最佳匹配，加权质量分数。
    exclude_indices: 本帧已占用的 gallery 下标，避免多人同时匹配到同一人。
    distance_threshold: 监控场景可略放宽距离阈值。
    """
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
        vecs, _ = _parse_registered_templates(known)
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
        template_vectors, quality_weights = _parse_registered_templates(known)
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
        else _recognition_threshold_for_dim(feat_dim)
    )
    gallery_size = max(1, len(known_features_list))
    small_gallery_size = int(getattr(Config, 'FACE_RECOGNITION_SMALL_GALLERY_SIZE', 8))
    is_small_gallery = gallery_size <= max(1, small_gallery_size)
    # Small galleries (e.g., 2 enrolled students) naturally produce smaller top-2 gaps.
    # Avoid over-strict fixed margin causing all matches to be rejected as "unknown".
    margin_scale = float(
        getattr(
            Config,
            'FACE_RECOGNITION_MARGIN_SCALE_SMALL_GALLERY' if is_small_gallery else 'FACE_RECOGNITION_MARGIN_SCALE_LARGE_GALLERY',
            0.35 if is_small_gallery else 0.6
        )
    )
    dynamic_floor = float(
        getattr(
            Config,
            'FACE_RECOGNITION_MIN_MARGIN_FLOOR_SMALL' if is_small_gallery else 'FACE_RECOGNITION_MIN_MARGIN_FLOOR_LARGE',
            0.008 if is_small_gallery else 0.02
        )
    )
    margin_threshold_factor = float(getattr(Config, 'FACE_RECOGNITION_MIN_MARGIN_THRESHOLD_FACTOR', 0.02))
    min_margin = max(dynamic_floor, threshold * max(0.0, margin_threshold_factor))
    min_confidence = float(_calibration.get('min_match_confidence', 0.06))
    if _in_fast_identity_bootstrap():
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

    # 仅一名学生已录入：不做 top2 区分度拦截
    if best_match >= 0 and gallery_size == 1 and best_distance < threshold:
        matched = True
        reject_reason = None
    # 小班级：距离领先第二名足够明显即可（低头/侧脸时 margin 常偏小）
    elif best_match >= 0 and is_small_gallery and best_distance < threshold:
        if distance_gap >= 0.02 or margin >= min_margin:
            matched = True
            reject_reason = None
        elif best_distance <= threshold * 0.72:
            matched = True
            reject_reason = None
    # 高置信匹配：直接通过，避免误报「区分度不足」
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
        _debug_log('recognize_gate_pre_confidence', {
            'bestDistance': round(float(best_distance), 6),
            'secondDistance': round(float(second_distance), 6) if second_distance < float('inf') else None,
            'margin': round(float(margin), 6),
            'threshold': round(float(threshold), 6),
            'minMargin': round(float(min_margin), 6),
            'minConfidence': round(float(min_confidence), 6),
            'matchedByDistanceMargin': bool(matched_by_distance_margin),
            'confidenceBeforeGate': float(confidence),
        }, 'H-B')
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
        _debug_log('recognize_gate_rejected', {
            'bestDistance': round(float(best_distance), 6),
            'secondDistance': round(float(second_distance), 6) if second_distance < float('inf') else None,
            'margin': round(float(margin), 6),
            'threshold': round(float(threshold), 6),
            'minMargin': round(float(min_margin), 6),
            'minConfidence': round(float(min_confidence), 6),
            'matchedByDistanceMargin': bool(matched_by_distance_margin),
            'rejectReason': reject_reason,
        }, 'H-B')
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


def get_performance_stats():
    svc = _get_embedding_service()
    sface_ready = bool(svc and svc.is_ready())
    pose_status = get_pose_model_status()
    return {
        'cascade_initialized': _init_status,
        'pose_ready': pose_status.get('pose_ready', False),
        'yolo_ready': pose_status.get('pose_ready', False),  # 兼容旧字段
        'pose_model': pose_status.get('pose_model'),
        'pose_model_path': pose_status.get('pose_model_path'),
        'sface_ready': sface_ready,
        'face_pipeline': 'yunet_sface' if sface_ready else 'lbp_legacy',
        'status': 'ready' if (_init_status or sface_ready) else 'not_initialized'
    }


_apply_startup_calibration_profile()
