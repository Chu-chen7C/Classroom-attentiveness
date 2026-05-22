import cv2
import numpy as np
import time
import logging
import os
import json
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field
from app.config import Config
from app.paths import project_root, backend_dir
from app.vision.camera_read import decode_base64_bgr
from app.vision.geometry import iou, stabilize_face_boxes, deduplicate_boxes, IOUTracker
from app.vision.head_pose import analyze_attention_state
from app.vision.head_angles import estimate_head_pose_degrees

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger('FaceRecognitionService')


@dataclass
class FaceDetectionConfig:
    """Configuration for face detection parameters - 优化版本减少ID切换"""
    min_face_area_ratio: float = 0.0045
    min_face_blur: float = 65.0
    min_match_confidence: float = 0.06
    min_match_margin: float = 0.045
    reid_similarity: float = 0.86
    reid_margin: float = 0.045
    id_confirm_min_votes: int = 2
    id_switch_min_votes: int = 4
    id_lock_sec: float = 3.0
    spatial_gate: float = 0.30
    spatial_switch_gate: float = 0.20
    cache_keep_sec: float = 5.0
    reid_update_min_conf: float = 0.15
    head_down_switch_extra_votes: int = 3
    live_face_conf_gate: float = 0.15
    face_reid_consistency_required: int = 1
    max_track_age: int = 5
    min_track_hits: int = 3
    use_kalman_filter: bool = True


@dataclass
class TrackedPerson:
    """Represents a tracked person with state history"""
    track_id: int
    bbox: Tuple[int, int, int, int]
    stable_state: Optional[str] = None
    history: List[str] = field(default_factory=list)
    attention_ema: Optional[float] = None
    eye_history: List[str] = field(default_factory=list)
    last_seen: float = 0.0
    identity_cache: Optional[Dict] = None
    reid_embedding: Optional[List[float]] = None
    identity_state: Optional[Dict] = None
    behavior: Optional[Dict] = None


@dataclass
class DetectionResult:
    """Result of face detection and analysis"""
    bbox: List[int]
    confidence: float
    attention_score: float
    attention_level: str
    state_type: str
    eye_status: str
    eye_count: int
    track_id: Optional[int] = None
    expression_type: str = 'neutral'
    posture_type: str = 'sitting_upright'
    matched_student: Optional[Dict] = None
    behavior: Optional[Dict] = None
    person_bbox: Optional[List[int]] = None
    pose_keypoints: Optional[List[List[float]]] = None
    pitch_deg: Optional[float] = None
    yaw_deg: Optional[float] = None
    roll_deg: Optional[float] = None
    person_track_id: Optional[int] = None
    identity_quality: Optional[Dict] = None


class FaceRecognitionService:
    """Service for face detection, recognition, and tracking"""

    def __init__(self, config: Optional[FaceDetectionConfig] = None):
        self.config = config or FaceDetectionConfig()
        self._init_status = False
        self._cascade_face = None
        self._cascade_eye = None
        self._cascade_profile = None
        self._dnn_face_net = None
        self._dnn_ready = False

        # Tracking state
        self._track_state = {
            'last_ts': 0.0,
            'last_box': None,
            'last_boxes': [],
            'last_count': 0,
        }

        # Person tracking
        self._state_tracker = {
            'next_id': 1,
            'tracks': {},
        }

        # IOU跟踪器 - 减少ID切换
        self._iou_tracker = IOUTracker(
            max_age=self.config.max_track_age,
            min_hits=self.config.min_track_hits,
            iou_threshold=0.3
        )

        # Classroom statistics
        self._classroom_stats_window = {
            'samples': [],
            'window_sec': float(getattr(Config, 'VISION_CLASSROOM_STATS_WINDOW_SEC', 5.0)),
        }

        # AI Models
        self._yolo_model = None
        self._yolo_ready = False
        self._yolo_names = {}
        self._pose_model = None
        self._pose_ready = False

        # Student data
        self._student_reid_bank = {}
        self._student_spatial_anchor = {}

        # Calibration profiles
        self._calibration_profile = 'manual'
        self._calibration_profiles = {
            'classroom_near': {
                'min_face_area_ratio': 0.0060,
                'min_face_blur': 62.0,
                'min_match_confidence': 0.07,
                'min_match_margin': 0.05,
                'reid_similarity': 0.86,
                'reid_margin': 0.05,
                'id_confirm_min_votes': 2,
                'id_switch_min_votes': 3,
                'id_lock_sec': 2.0,
                'spatial_gate': 0.24,
                'spatial_switch_gate': 0.18,
            },
            'classroom_mid': {
                'min_face_area_ratio': 0.0045,
                'min_face_blur': 65.0,
                'min_match_confidence': 0.08,
                'min_match_margin': 0.055,
                'reid_similarity': 0.87,
                'reid_margin': 0.055,
                'id_confirm_min_votes': 2,
                'id_switch_min_votes': 4,
                'id_lock_sec': 2.4,
                'spatial_gate': 0.22,
                'spatial_switch_gate': 0.16,
                'cache_keep_sec': 4.8,
                'reid_update_min_conf': 0.2,
                'head_down_switch_extra_votes': 2,
                'live_face_conf_gate': 0.2,
                'face_reid_consistency_required': 1,
            },
            'classroom_far': {
                'min_face_area_ratio': 0.0030,
                'min_face_blur': 72.0,
                'min_match_confidence': 0.11,
                'min_match_margin': 0.07,
                'reid_similarity': 0.90,
                'reid_margin': 0.07,
                'id_confirm_min_votes': 3,
                'id_switch_min_votes': 5,
                'id_lock_sec': 3.2,
                'spatial_gate': 0.18,
                'spatial_switch_gate': 0.12,
                'cache_keep_sec': 5.5,
                'reid_update_min_conf': 0.24,
                'head_down_switch_extra_votes': 3,
                'live_face_conf_gate': 0.24,
                'face_reid_consistency_required': 1,
            },
        }

        # Initialize models
        self._apply_startup_calibration_profile()

    def _normalize_vector(self, vec: List[float]) -> List[float]:
        """Normalize a vector to unit length"""
        arr = np.array(vec, dtype=np.float32)
        norm = float(np.linalg.norm(arr))
        if norm <= 1e-8:
            return arr.tolist()
        return (arr / norm).tolist()

    def _resample_vector(self, vec: List[float], target_dim: int) -> List[float]:
        """Resample vector to target dimension"""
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

    def _extract_identity_context_feature(self, image_bgr: np.ndarray, face_bbox: Tuple[int, int, int, int], target_dim: int) -> List[float]:
        """Extract identity context features from image region"""
        if image_bgr is None or target_dim <= 0 or face_bbox is None:
            return [0.0] * target_dim

        ih, iw = image_bgr.shape[:2]
        x, y, w, h = map(int, face_bbox)

        # Approximate upper-body ROI under face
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

        ctx = self._resample_vector(raw.tolist(), target_dim)
        return self._normalize_vector(ctx)

    def _evaluate_face_roi_quality(self, face_gray: np.ndarray, image_shape: Tuple[int, int], face_bbox: Tuple[int, int, int, int]) -> Dict[str, Any]:
        """Evaluate the quality of a face ROI"""
        if face_gray is None or face_gray.size == 0:
            return {'ok': False, 'score': 0.0, 'reason': 'empty_face'}

        ih, iw = image_shape[:2]
        x, y, w, h = map(int, face_bbox)

        blur_val = float(cv2.Laplacian(face_gray, cv2.CV_64F).var())
        mean_light = float(np.mean(face_gray))
        area_ratio = float((w * h) / max(1.0, ih * iw))

        # Weighted quality score
        blur_score = min(1.0, blur_val / 180.0)
        light_score = max(0.0, 1.0 - abs(mean_light - 130.0) / 110.0)
        area_score = min(1.0, area_ratio / 0.02)
        quality = 0.45 * blur_score + 0.25 * light_score + 0.30 * area_score

        ok = blur_val >= 55.0 and area_ratio >= 0.004 and (45.0 <= mean_light <= 225.0)
        reason = 'ok' if ok else f'blur={blur_val:.1f},light={mean_light:.1f},area={area_ratio:.4f}'

        return {'ok': ok, 'score': round(float(quality), 4), 'reason': reason}

    def _init_cascades(self) -> bool:
        """Initialize cascade classifiers"""
        if self._init_status and self._cascade_face is not None:
            return True

        import os, shutil, tempfile

        def _load(path):
            c = cv2.CascadeClassifier(path)
            return c if not c.empty() else None

        temp_dir = tempfile.gettempdir()

        face_path = os.path.join(temp_dir, 'hc_face.xml')
        if os.path.exists(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'):
            shutil.copy2(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml', face_path)
        self._cascade_face = _load(face_path)

        eye_path = os.path.join(temp_dir, 'hc_eye.xml')
        if os.path.exists(cv2.data.haarcascades + 'haarcascade_eye.xml'):
            shutil.copy2(cv2.data.haarcascades + 'haarcascade_eye.xml', eye_path)
        self._cascade_eye = _load(eye_path)

        profile_path = os.path.join(temp_dir, 'hc_profile.xml')
        if os.path.exists(cv2.data.haarcascades + 'haarcascade_profileface.xml'):
            shutil.copy2(cv2.data.haarcascades + 'haarcascade_profileface.xml', profile_path)
        self._cascade_profile = _load(profile_path)

        self._init_status = (self._cascade_face is not None)
        self._init_dnn_face_detector()

        if self._init_status:
            logger.info("[Init] ✅ 人脸检测器初始化成功")
        else:
            logger.error("[Init] ❌ 人脸检测器初始化失败")

        return self._init_status

    def _init_dnn_face_detector(self) -> bool:
        """Initialize DNN face detector"""
        if self._dnn_ready and self._dnn_face_net is not None:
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
                    self._dnn_face_net = cv2.dnn.readNet(tmp_pb, tmp_pbtxt)
                    self._dnn_ready = True
                    logger.info("[Init] ✅ DNN 人脸检测器初始化成功")
                    return True
                except Exception as e:
                    logger.warning(f"[Init] DNN 初始化失败: {e}")

        self._dnn_ready = False
        return False

    def detect_faces(self, image_data: str) -> List[Dict[str, Any]]:
        """Detect faces in image"""
        image = decode_base64_bgr(image_data)
        if image is None:
            return []

        if not self._init_cascades():
            return []

        faces = self._detect_faces_robust(image)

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

    def extract_face_features(self, image_data: str) -> Optional[List[float]]:
        """Extract face features for recognition"""
        image = decode_base64_bgr(image_data)
        if image is None:
            return None

        if not self._init_cascades():
            return None

        # Face detection and feature extraction logic here
        # This is a simplified version - the full implementation would include
        # the complete LBP and context feature extraction

        return None  # Placeholder

    def process_frame_for_monitoring(self, image_base64: str, students_data: Optional[List[Dict]] = None) -> Dict[str, Any]:
        """Process frame for monitoring - main analysis function"""
        frame_start = time.perf_counter()

        image = decode_base64_bgr(image_base64)
        if image is None:
            return {
                'faces': [],
                'totalFaces': 0,
                'avgAttentionScore': 0,
                'error': '无法解码图像',
                'processingTimeMs': 0,
            }

        if not self._init_cascades():
            return {
                'faces': [],
                'totalFaces': 0,
                'avgAttentionScore': 0,
                'error': '级联分类器未初始化',
                'processingTimeMs': round((time.perf_counter() - frame_start) * 1000, 1),
            }

        # Main processing logic would go here
        # This is a simplified version

        elapsed_ms = (time.perf_counter() - frame_start) * 1000

        return {
            'faces': [],
            'totalFaces': 0,
            'avgAttentionScore': 0,
            'processingTimeMs': round(elapsed_ms, 1)
        }

    def _detect_faces_robust(self, image_bgr: np.ndarray) -> List[Tuple[int, int, int, int]]:
        """
        优化的人脸检测 - 优先使用DNN，级联作为补充
        减少重复计算，提升检测准确率
        """
        h, w = image_bgr.shape[:2]

        dnn_boxes = self._detect_faces_dnn(image_bgr)
        if dnn_boxes:
            boxes = stabilize_face_boxes(dnn_boxes, image_bgr.shape)
            if len(boxes) >= 1:
                return boxes

        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(gray)

        detect_scale = 1.0
        wide_px = int(Config.VISION_FACE_DETECT_WIDE_PX)
        med_px = int(Config.VISION_FACE_DETECT_MED_PX)

        if w > wide_px:
            detect_scale = 0.5
        elif w > med_px:
            detect_scale = 0.65

        work = enhanced
        if detect_scale < 1.0:
            work = cv2.resize(enhanced, (int(w * detect_scale), int(h * detect_scale)))

        raw = self._cascade_face.detectMultiScale(
            work,
            scaleFactor=1.1,
            minNeighbors=4,
            minSize=(24, 24),
            flags=cv2.CASCADE_SCALE_IMAGE
        )

        boxes = [tuple(map(int, b)) for b in raw] if len(raw) > 0 else []

        if detect_scale < 1.0 and boxes:
            inv = 1.0 / detect_scale
            boxes = [(int(x * inv), int(y * inv), int(wb * inv), int(hb * inv)) for (x, y, wb, hb) in boxes]

        boxes = stabilize_face_boxes(boxes, image_bgr.shape)

        if dnn_boxes and boxes:
            all_boxes = list(dnn_boxes) + list(boxes)
            boxes = deduplicate_boxes(all_boxes, iou_threshold=0.5)

        return boxes

    def _detect_faces_dnn(self, image_bgr: np.ndarray, conf_threshold: Optional[float] = None) -> List[Tuple[int, int, int, int]]:
        """Detect faces using DNN"""
        if conf_threshold is None:
            conf_threshold = float(Config.VISION_DNN_FACE_CONF)
        if not self._dnn_ready or self._dnn_face_net is None:
            return []

        h, w = image_bgr.shape[:2]
        blob = cv2.dnn.blobFromImage(image_bgr, 1.0, (300, 300), (104.0, 177.0, 123.0))
        self._dnn_face_net.setInput(blob)
        detections = self._dnn_face_net.forward()

        boxes = []
        for i in range(detections.shape[2]):
            conf = float(detections[0, 0, i, 2])
            if conf < conf_threshold:
                continue

            x1 = int(detections[0, 0, i, 3] * w)
            y1 = int(detections[0, 0, i, 4] * h)
            x2 = int(detections[0, 0, i, 5] * w)
            y2 = int(detections[0, 0, i, 6] * h)

            x1 = max(0, min(x1, w - 1))
            y1 = max(0, min(y1, h - 1))
            x2 = max(0, min(x2, w))
            y2 = max(0, min(y2, h))

            bw = max(0, x2 - x1)
            bh = max(0, y2 - y1)

            if bw > 0 and bh > 0:
                boxes.append((x1, y1, bw, bh))

        return boxes

    def _apply_startup_calibration_profile(self):
        """Apply startup calibration profile"""
        profile = str(getattr(Config, 'RECOG_CALIBRATION_PROFILE', 'classroom_mid')).strip()
        if profile not in self._calibration_profiles:
            profile = 'classroom_mid'

        # Auto-select by distance/fov if profile not explicitly trusted
        distance_m = float(getattr(Config, 'CAMERA_DISTANCE_M', 10.0))
        fov_deg = float(getattr(Config, 'CAMERA_FOV_DEG', 78.0))

        if distance_m >= 15.0:
            profile = 'classroom_far'
        elif distance_m <= 6.0 and fov_deg <= 75.0:
            profile = 'classroom_near'
        elif profile not in self._calibration_profiles:
            profile = 'classroom_mid'

        # Update config with profile values
        profile_config = self._calibration_profiles.get(profile, self._calibration_profiles['classroom_mid'])
        for key, value in profile_config.items():
            setattr(self.config, key, value)

        self._calibration_profile = profile
        logger.info(f"[Calib] startup profile={profile}, distance={distance_m}m, fov={fov_deg}deg")

    def get_calibration(self) -> Dict[str, Any]:
        """Get current calibration settings"""
        payload = {k: v for k, v in self.config.__dict__.items() if not k.startswith('_')}
        payload['profile'] = self._calibration_profile
        payload['cameraDistanceM'] = float(getattr(Config, 'CAMERA_DISTANCE_M', 10.0))
        payload['cameraFovDeg'] = float(getattr(Config, 'CAMERA_FOV_DEG', 78.0))
        return payload

    def update_calibration(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """Update calibration settings"""
        if not isinstance(data, dict):
            return self.get_calibration()

        profile = data.get('profile')
        if isinstance(profile, str) and profile in self._calibration_profiles:
            profile_config = self._calibration_profiles