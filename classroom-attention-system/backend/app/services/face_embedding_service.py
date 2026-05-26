"""
深度学习人脸识别服务 - 增强版本
使用 OpenCV FaceRecognizerSF (SFace) 进行高精度人脸识别
支持人脸关键点检测、对齐、质量评估
"""
import cv2
import numpy as np
import logging
import math
import os
import shutil
import threading
import time
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger('FaceEmbeddingService')

_ASCII_MODEL_CACHE: Optional[Path] = None


def _opencv_model_path(model_path: Path) -> str:
    """
    OpenCV DNN 在 Windows 上无法读取含非 ASCII 字符的 ONNX 绝对路径。
    将模型复制到 LOCALAPPDATA 下的纯 ASCII 缓存目录后再加载。
    """
    global _ASCII_MODEL_CACHE
    resolved = model_path.resolve()
    if not resolved.exists():
        raise FileNotFoundError(resolved)

    path_str = str(resolved)
    if os.name != 'nt' or all(ord(c) < 128 for c in path_str):
        return path_str

    if _ASCII_MODEL_CACHE is None:
        local_app = os.environ.get('LOCALAPPDATA') or os.environ.get('TEMP') or '.'
        _ASCII_MODEL_CACHE = Path(local_app) / 'classroom-attention-system' / 'models'
    _ASCII_MODEL_CACHE.mkdir(parents=True, exist_ok=True)

    cached = _ASCII_MODEL_CACHE / resolved.name
    if (
        not cached.exists()
        or cached.stat().st_size != resolved.stat().st_size
        or cached.stat().st_mtime < resolved.stat().st_mtime
    ):
        shutil.copy2(resolved, cached)
        logger.info("[FaceEmbedding] 已缓存模型到 ASCII 路径: %s", cached)
    return str(cached)


@dataclass
class FaceQualityResult:
    """人脸质量评估结果"""
    score: float
    blur_score: float
    brightness_score: float
    contrast_score: float
    pose_score: float
    size_score: float
    is_good_quality: bool
    reason: str


@dataclass
class FaceEmbeddingResult:
    """人脸特征提取结果"""
    embedding: List[float]
    quality: FaceQualityResult
    face_box: Tuple[int, int, int, int]
    landmarks: Optional[List[Tuple[int, int]]]
    aligned_face: Optional[np.ndarray]


class FaceEmbeddingService:
    """
    深度学习人脸识别服务
    
    特性：
    1. 使用 SFace 模型进行高精度人脸特征提取
    2. 人脸关键点检测和对齐
    3. 人脸质量评估
    4. 支持批量处理
    """

    # 人脸关键点索引（5点模型）
    LEFT_EYE_IDX = 0
    RIGHT_EYE_IDX = 1
    NOSE_IDX = 2
    LEFT_MOUTH_IDX = 3
    RIGHT_MOUTH_IDX = 4

    # 标准人脸关键点（用于对齐）
    STANDARD_LANDMARKS = np.array([
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041]
    ], dtype=np.float32)

    def __init__(self, model_dir: Optional[str] = None, device: str = 'cpu'):
        self._initialized = False
        self._face_detector = None
        self._face_recognizer = None
        self._landmark_detector = None
        self._detect_lock = threading.Lock()
        self._device = device
        self._embedding_dim = 128
        
        if model_dir is None:
            model_dir = self._get_default_model_dir()
        self._model_dir = Path(model_dir)
        
        self._init_models()

    def _get_default_model_dir(self) -> str:
        """获取默认模型目录"""
        backend_dir = Path(__file__).parent.parent.parent
        model_dir = backend_dir / 'models'
        model_dir.mkdir(parents=True, exist_ok=True)
        return str(model_dir)

    def _init_models(self) -> bool:
        """初始化所有模型"""
        if self._initialized:
            return True

        try:
            self._init_face_recognizer()
            self._init_landmark_detector()
            self._initialized = True
            logger.info("[FaceEmbedding] 模型初始化成功")
            return True
        except Exception as e:
            logger.error("[FaceEmbedding] 模型初始化失败: %s", e)
            return False

    def _init_face_recognizer(self):
        """初始化人脸识别模型（SFace）"""
        try:
            from app.config import Config
            score_threshold = float(getattr(Config, 'FACE_ENROLL_YUNET_SCORE_THRESHOLD', 0.45))
            self._face_detector = cv2.FaceDetectorYN.create(
                _opencv_model_path(self._model_dir / 'face_detection_yunet_2023mar.onnx'),
                "",
                (320, 320),
                score_threshold=score_threshold,
                nms_threshold=0.3,
                top_k=5000
            )
            logger.info("[FaceEmbedding] YuNet 人脸检测器初始化成功")
        except Exception as e:
            logger.warning("[FaceEmbedding] YuNet 初始化失败，使用级联分类器: %s", e)
            self._face_detector = None

        try:
            self._face_recognizer = cv2.FaceRecognizerSF.create(
                _opencv_model_path(self._model_dir / 'face_recognition_sface_2021dec.onnx'),
                ""
            )
            logger.info("[FaceEmbedding] SFace 人脸识别器初始化成功")
        except Exception as e:
            logger.warning("[FaceEmbedding] SFace 初始化失败: %s", e)
            self._face_recognizer = None

    def _init_landmark_detector(self):
        """初始化人脸关键点检测器"""
        try:
            landmark_model = self._model_dir / 'face_landmark_with_attention.onnx'
            if landmark_model.exists():
                self._landmark_detector = cv2.FaceDetectorYN.create(
                    _opencv_model_path(landmark_model),
                    "",
                    (320, 320)
                )
                logger.info("[FaceEmbedding] 关键点检测器初始化成功")
            else:
                self._landmark_detector = None
        except Exception as e:
            logger.warning("[FaceEmbedding] 关键点检测器初始化失败: %s", e)
            self._landmark_detector = None

    def is_ready(self) -> bool:
        """YuNet + SFace 均可用时视为就绪（录入与监控统一深度特征链路）。"""
        return (
            self._initialized
            and self._face_recognizer is not None
            and self._face_detector is not None
        )

    def has_recognizer(self) -> bool:
        """SFace 识别器可用（可与外部检测框配合用于录入）。"""
        return self._initialized and self._face_recognizer is not None

    def has_detector(self) -> bool:
        return self._face_detector is not None

    @staticmethod
    def _finite_float(value) -> Optional[float]:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    def _parse_yunet_detection(
        self, det, img_w: int, img_h: int, conf_threshold: float
    ) -> Optional[Dict]:
        """过滤 YuNet 无效输出（inf/nan/越界），避免 int 转换与 OpenCV 崩溃。"""
        if det is None or len(det) < 5:
            return None

        confidence = self._finite_float(det[-1])
        if confidence is None or confidence < conf_threshold:
            return None

        x = self._finite_float(det[0])
        y = self._finite_float(det[1])
        w_box = self._finite_float(det[2])
        h_box = self._finite_float(det[3])
        if x is None or y is None or w_box is None or h_box is None:
            return None
        if w_box < 2 or h_box < 2:
            return None

        x_i = max(0, min(int(round(x)), max(img_w - 1, 0)))
        y_i = max(0, min(int(round(y)), max(img_h - 1, 0)))
        w_i = max(1, min(int(round(w_box)), img_w - x_i))
        h_i = max(1, min(int(round(h_box)), img_h - y_i))
        if w_i < 2 or h_i < 2:
            return None

        landmarks = None
        if len(det) > 14:
            parsed_landmarks = []
            for i in range(5):
                lx = self._finite_float(det[4 + i * 2])
                ly = self._finite_float(det[4 + i * 2 + 1])
                if lx is None or ly is None:
                    parsed_landmarks = []
                    break
                parsed_landmarks.append((
                    max(0, min(int(round(lx)), img_w - 1)),
                    max(0, min(int(round(ly)), img_h - 1)),
                ))
            if len(parsed_landmarks) == 5:
                landmarks = parsed_landmarks

        return {
            'bbox': (x_i, y_i, w_i, h_i),
            'confidence': confidence,
            'landmarks': landmarks,
            'row': np.array(det, dtype=np.float32),
        }

    def detect_faces_with_rows(
        self, image: np.ndarray, conf_threshold: float = 0.5
    ) -> List[Dict]:
        """
        检测人脸并保留 YuNet 原始输出行（供 SFace alignCrop 使用）。
        """
        if image is None or image.size == 0:
            return []

        faces: List[Dict] = []
        if self._face_detector is None:
            return faces

        h, w = image.shape[:2]
        with self._detect_lock:
            try:
                self._face_detector.setInputSize((w, h))
                _, detections = self._face_detector.detect(image)
            except cv2.error as exc:
                logger.warning("[FaceEmbedding] YuNet detect 失败，跳过本帧: %s", exc)
                return faces

        if detections is None:
            return faces

        for det in detections:
            parsed = self._parse_yunet_detection(det, w, h, conf_threshold)
            if parsed is not None:
                faces.append(parsed)
        return faces

    def detect_faces(self, image: np.ndarray, conf_threshold: float = 0.5) -> List[Dict]:
        """
        检测人脸
        
        Args:
            image: BGR格式图像
            conf_threshold: 置信度阈值
            
        Returns:
            人脸列表，每个包含 bbox, confidence, landmarks
        """
        if image is None or image.size == 0:
            return []

        faces = self.detect_faces_with_rows(image, conf_threshold=conf_threshold)
        for item in faces:
            item.pop('row', None)

        if not faces:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
            detected = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(30, 30))
            
            for x, y, w_box, h_box in detected:
                faces.append({
                    'bbox': (int(x), int(y), int(w_box), int(h_box)),
                    'confidence': 0.8,
                    'landmarks': None
                })

        return faces

    def align_face(self, image: np.ndarray, face_box: Tuple[int, int, int, int], 
                   landmarks: Optional[List[Tuple[int, int]]] = None) -> np.ndarray:
        """
        人脸对齐
        
        Args:
            image: 原始图像
            face_box: 人脸边界框 (x, y, w, h)
            landmarks: 人脸关键点（可选）
            
        Returns:
            对齐后的人脸图像 (112x112)
        """
        target_size = (112, 112)
        
        if landmarks is not None and len(landmarks) >= 5:
            src_landmarks = np.array(landmarks[:5], dtype=np.float32)
            
            norm_dst = self.STANDARD_LANDMARKS.copy()
            norm_dst[:, 0] = norm_dst[:, 0] * target_size[0] / 112.0
            norm_dst[:, 1] = norm_dst[:, 1] * target_size[1] / 112.0
            
            transform = cv2.getAffineTransform(src_landmarks[:3], norm_dst[:3])
            aligned = cv2.warpAffine(image, transform, target_size)
            return aligned

        x, y, w, h = face_box
        pad = int(max(w, h) * 0.2)
        
        ih, iw = image.shape[:2]
        x1 = max(0, x - pad)
        y1 = max(0, y - pad)
        x2 = min(iw, x + w + pad)
        y2 = min(ih, y + h + pad)
        
        face_roi = image[y1:y2, x1:x2]
        if face_roi.size == 0:
            return np.zeros((target_size[1], target_size[0], 3), dtype=np.uint8)
        
        aligned = cv2.resize(face_roi, target_size)
        return aligned

    def assess_quality(self, face_image: np.ndarray, face_box: Tuple[int, int, int, int],
                       image_shape: Tuple[int, int]) -> FaceQualityResult:
        """
        评估人脸质量
        
        Args:
            face_image: 人脸图像
            face_box: 人脸边界框
            image_shape: 原始图像尺寸 (h, w)
            
        Returns:
            质量评估结果
        """
        if face_image is None or face_image.size == 0:
            return FaceQualityResult(0, 0, 0, 0, 0, 0, False, "empty_face")

        gray = cv2.cvtColor(face_image, cv2.COLOR_BGR2GRAY) if len(face_image.shape) == 3 else face_image
        
        blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        blur_norm = min(1.0, blur_score / 100.0)
        
        mean_brightness = float(np.mean(gray))
        brightness_score = 1.0 - abs(mean_brightness - 128) / 128.0
        brightness_score = max(0, min(1, brightness_score))
        
        contrast_score = float(np.std(gray)) / 128.0
        contrast_score = max(0, min(1, contrast_score))
        
        img_h, img_w = image_shape[:2]
        face_area = face_box[2] * face_box[3]
        img_area = img_h * img_w
        area_ratio = face_area / img_area
        size_score = min(1.0, area_ratio / 0.05)
        
        aspect_ratio = face_box[2] / max(1, face_box[3])
        pose_score = 1.0 - abs(aspect_ratio - 1.0) / 0.5
        pose_score = max(0, min(1, pose_score))
        
        total_score = (
            0.35 * blur_norm +
            0.20 * brightness_score +
            0.15 * contrast_score +
            0.15 * size_score +
            0.15 * pose_score
        )
        
        is_good = (
            blur_score >= 22 and
            35 <= mean_brightness <= 235 and
            area_ratio >= 0.003
        )
        
        reason = "ok" if is_good else self._get_quality_reason(
            blur_score, mean_brightness, area_ratio
        )
        
        return FaceQualityResult(
            score=round(total_score, 3),
            blur_score=round(blur_norm, 3),
            brightness_score=round(brightness_score, 3),
            contrast_score=round(contrast_score, 3),
            pose_score=round(pose_score, 3),
            size_score=round(size_score, 3),
            is_good_quality=is_good,
            reason=reason
        )

    def _get_quality_reason(self, blur: float, brightness: float, area_ratio: float) -> str:
        """获取质量不合格原因"""
        reasons = []
        if blur < 30:
            reasons.append("模糊")
        if brightness < 40:
            reasons.append("光线不足")
        elif brightness > 220:
            reasons.append("过曝")
        if area_ratio < 0.005:
            reasons.append("人脸过小")
        return ",".join(reasons) if reasons else "ok"

    @staticmethod
    def _normalize_embedding(feat: np.ndarray) -> List[float]:
        vec = feat.flatten().astype(np.float32)
        norm = float(np.linalg.norm(vec))
        if norm > 1e-8:
            vec = vec / norm
        return [round(float(x), 6) for x in vec]

    def extract_from_det_row(self, image: np.ndarray, det_row: np.ndarray) -> Optional[List[float]]:
        """使用 YuNet 检测行 + SFace alignCrop/feature（推荐路径）。"""
        if not self.is_ready() or image is None or image.size == 0:
            return None
        try:
            det = np.array(det_row, dtype=np.float32).reshape(-1)
            aligned = self._face_recognizer.alignCrop(image, det)
            feat = self._face_recognizer.feature(aligned)
            return self._normalize_embedding(feat)
        except Exception as e:
            logger.debug("[FaceEmbedding] alignCrop 特征提取失败: %s", e)
            return None

    def extract_best_from_image(
        self, image: np.ndarray, conf_threshold: float = 0.5
    ) -> Optional[FaceEmbeddingResult]:
        """检测最大人脸并提取 SFace 特征（录入用，多阈值/缩放增强）。"""
        if image is None or image.size == 0 or not self.has_recognizer():
            return None

        work = image
        scale = 1.0
        h, w = image.shape[:2]
        max_side = max(h, w)
        if max_side > 1280:
            scale = 1280.0 / max_side
            work = cv2.resize(image, (int(w * scale), int(h * scale)))

        faces = []
        thresholds = sorted({
            float(conf_threshold),
            0.45, 0.35, 0.28, 0.22,
        })
        if self.has_detector():
            for thr in thresholds:
                faces = self.detect_faces_with_rows(work, conf_threshold=thr)
                if faces:
                    break

        if not faces:
            return None

        best = max(faces, key=lambda f: f['bbox'][2] * f['bbox'][3])
        if scale != 1.0:
            x, y, bw, bh = best['bbox']
            inv = 1.0 / scale
            best = dict(best)
            best['bbox'] = (int(x * inv), int(y * inv), int(bw * inv), int(bh * inv))
            if best.get('landmarks'):
                best['landmarks'] = [
                    (int(lx * inv), int(ly * inv)) for lx, ly in best['landmarks']
                ]
            if best.get('row') is not None:
                row = np.array(best['row'], dtype=np.float32).copy()
                row[0:4] *= inv
                if len(row) > 14:
                    for i in range(5):
                        row[4 + i * 2] *= inv
                        row[4 + i * 2 + 1] *= inv
                best['row'] = row

        if best.get('row') is not None and self.has_detector():
            return self.process_face_from_row(image, best)
        return self.process_face(image, best['bbox'], best.get('landmarks'))

    def process_face_from_row(self, image: np.ndarray, face_det: Dict) -> FaceEmbeddingResult:
        face_box = face_det['bbox']
        landmarks = face_det.get('landmarks')
        row = face_det.get('row')
        aligned_face = self.align_face(image, face_box, landmarks)
        quality = self.assess_quality(aligned_face, face_box, image.shape)
        embedding = None
        if row is not None:
            embedding = self.extract_from_det_row(image, row)
        if embedding is None:
            embedding = self.extract_embedding(image, face_box, landmarks)
        if embedding is None:
            embedding = [0.0] * self._embedding_dim
        return FaceEmbeddingResult(
            embedding=embedding,
            quality=quality,
            face_box=face_box,
            landmarks=landmarks,
            aligned_face=aligned_face if quality.is_good_quality else None,
        )

    def extract_for_bbox(
        self,
        image: np.ndarray,
        face_bbox: Tuple[int, int, int, int],
        conf_threshold: float = 0.5,
        min_iou: float = 0.25,
    ) -> Optional[FaceEmbeddingResult]:
        """在整帧上匹配 YuNet 检测框并提取特征（监控用）。"""
        if image is None or image.size == 0 or not self.is_ready():
            return None

        def _box_iou(a, b):
            ax, ay, aw, ah = a
            bx, by, bw, bh = b
            x1 = max(ax, bx)
            y1 = max(ay, by)
            x2 = min(ax + aw, bx + bw)
            y2 = min(ay + ah, by + bh)
            inter = max(0, x2 - x1) * max(0, y2 - y1)
            union = aw * ah + bw * bh - inter
            return inter / union if union > 0 else 0.0

        faces = self.detect_faces_with_rows(image, conf_threshold=conf_threshold)
        best_det = None
        best_iou = 0.0
        for det in faces:
            ov = _box_iou(det['bbox'], face_bbox)
            if ov > best_iou:
                best_iou = ov
                best_det = det

        if best_det is not None and best_iou >= min_iou:
            return self.process_face_from_row(image, best_det)

        return self.process_face(
            image,
            face_bbox,
            landmarks=None,
        )

    def quality_to_dict(self, quality: FaceQualityResult) -> dict:
        return {
            'ok': bool(quality.is_good_quality),
            'score': float(quality.score),
            'reason': quality.reason,
            'blur': quality.blur_score,
            'brightness': quality.brightness_score,
            'contrast': quality.contrast_score,
            'pose': quality.pose_score,
            'size': quality.size_score,
        }

    def extract_embedding(self, image: np.ndarray, face_box: Tuple[int, int, int, int],
                          landmarks: Optional[List[Tuple[int, int]]] = None) -> Optional[List[float]]:
        """
        提取人脸特征向量
        
        Args:
            image: 原始图像
            face_box: 人脸边界框
            landmarks: 人脸关键点（可选）
            
        Returns:
            128维特征向量
        """
        if not self.has_recognizer():
            return None

        try:
            aligned_face = self.align_face(image, face_box, landmarks)
            embedding = self._face_recognizer.feature(aligned_face)
            return self._normalize_embedding(embedding)
        except Exception as e:
            logger.error("[FaceEmbedding] 特征提取失败: %s", e)
            return None

    def _extract_traditional_features(self, face_image: np.ndarray, target_dim: int = 128) -> List[float]:
        """传统特征提取（备用方案）"""
        if face_image is None or face_image.size == 0:
            return [0.0] * target_dim

        gray = cv2.cvtColor(face_image, cv2.COLOR_BGR2GRAY) if len(face_image.shape) == 3 else face_image
        gray = cv2.resize(gray, (64, 64))
        
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        mag, ang = cv2.cartToPolar(gx, gy, angleInDegrees=True)
        
        hog_hist, _ = np.histogram(ang, bins=16, range=(0, 360), weights=mag)
        lbp = self._compute_lbp(gray)
        
        feat = np.concatenate([hog_hist, lbp]).astype(np.float32)
        feat = feat / (np.linalg.norm(feat) + 1e-8)
        
        if len(feat) < target_dim:
            feat = np.pad(feat, (0, target_dim - len(feat)))
        else:
            feat = feat[:target_dim]
        
        return [round(float(x), 6) for x in feat]

    def _compute_lbp(self, gray: np.ndarray, num_points: int = 24, radius: int = 3) -> np.ndarray:
        """计算LBP特征"""
        h, w = gray.shape
        lbp = np.zeros((h - 2 * radius, w - 2 * radius), dtype=np.uint8)
        
        for i in range(radius, h - radius):
            for j in range(radius, w - radius):
                center = gray[i, j]
                code = 0
                for p in range(num_points):
                    angle = 2 * np.pi * p / num_points
                    x = int(i + radius * np.cos(angle))
                    y = int(j + radius * np.sin(angle))
                    if 0 <= x < h and 0 <= y < w:
                        if gray[x, y] >= center:
                            code |= (1 << p)
                lbp[i - radius, j - radius] = code
        
        hist, _ = np.histogram(lbp, bins=256, range=(0, 256))
        hist = hist.astype(np.float32)
        hist = hist / (hist.sum() + 1e-8)
        return hist

    def process_face(self, image: np.ndarray, face_box: Tuple[int, int, int, int],
                     landmarks: Optional[List[Tuple[int, int]]] = None) -> FaceEmbeddingResult:
        """
        完整的人脸处理流程
        
        Args:
            image: 原始图像
            face_box: 人脸边界框
            landmarks: 人脸关键点（可选）
            
        Returns:
            完整的处理结果
        """
        aligned_face = self.align_face(image, face_box, landmarks)
        quality = self.assess_quality(aligned_face, face_box, image.shape)
        embedding = self.extract_embedding(image, face_box, landmarks)
        
        if embedding is None:
            embedding = [0.0] * self._embedding_dim
        
        return FaceEmbeddingResult(
            embedding=embedding,
            quality=quality,
            face_box=face_box,
            landmarks=landmarks,
            aligned_face=aligned_face if quality.is_good_quality else None
        )

    def compare_faces(self, embedding1: List[float], embedding2: List[float], 
                      metric: str = 'cosine') -> float:
        """
        比较两个人脸特征的相似度
        
        Args:
            embedding1: 第一个特征向量
            embedding2: 第二个特征向量
            metric: 距离度量 ('cosine' 或 'euclidean')
            
        Returns:
            相似度分数 (0-1)
        """
        v1 = np.array(embedding1, dtype=np.float32)
        v2 = np.array(embedding2, dtype=np.float32)
        
        if metric == 'cosine':
            norm1 = np.linalg.norm(v1)
            norm2 = np.linalg.norm(v2)
            if norm1 < 1e-8 or norm2 < 1e-8:
                return 0.0
            similarity = float(np.dot(v1, v2) / (norm1 * norm2))
            return (similarity + 1.0) / 2.0
        else:
            distance = float(np.linalg.norm(v1 - v2))
            return max(0, 1.0 - distance / 2.0)

    def match_face(self, embedding: List[float], known_faces: Dict[str, List[float]],
                   threshold: float = 0.6) -> Optional[Dict]:
        """
        匹配人脸到已知人脸库
        
        Args:
            embedding: 待匹配的特征向量
            known_faces: 已知人脸字典 {id: embedding}
            threshold: 匹配阈值
            
        Returns:
            匹配结果或None
        """
        if not embedding or not known_faces:
            return None

        best_match = None
        best_score = 0.0
        second_score = 0.0

        for face_id, known_emb in known_faces.items():
            score = self.compare_faces(embedding, known_emb)
            if score > best_score:
                second_score = best_score
                best_score = score
                best_match = face_id
            elif score > second_score:
                second_score = score

        margin = best_score - second_score
        
        if best_score >= threshold and margin >= 0.05:
            return {
                'id': best_match,
                'score': round(best_score, 4),
                'margin': round(margin, 4),
                'confidence': 'high' if best_score >= 0.8 else 'medium'
            }
        
        return None


_face_embedding_service = None


def get_face_embedding_service() -> FaceEmbeddingService:
    """
    Lazily initialize the global face embedding service.
    This avoids expensive model initialization during module import.
    """
    global _face_embedding_service
    if _face_embedding_service is None:
        _face_embedding_service = FaceEmbeddingService()
    return _face_embedding_service
