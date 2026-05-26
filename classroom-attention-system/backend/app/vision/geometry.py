"""Face / head box geometry helpers (NMS, filtering, stabilization).
优化版本：添加卡尔曼滤波和IOU跟踪器支持
"""
from typing import List, Tuple, Optional
import numpy as np

Box = Tuple[int, int, int, int]


def iou(a: Box, b: Box) -> float:
    """计算两个边界框的IOU"""
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ax2, ay2 = ax1 + aw, ay1 + ah
    bx2, by2 = bx1 + bw, by1 + bh

    inter_x1 = max(ax1, bx1)
    inter_y1 = max(ay1, by1)
    inter_x2 = min(ax2, bx2)
    inter_y2 = min(ay2, by2)

    inter_w = max(0, inter_x2 - inter_x1)
    inter_h = max(0, inter_y2 - inter_y1)
    inter_area = inter_w * inter_h
    if inter_area == 0:
        return 0.0

    area_a = aw * ah
    area_b = bw * bh
    union = area_a + area_b - inter_area
    if union <= 0:
        return 0.0
    return inter_area / union


def center_distance(a: Box, b: Box) -> float:
    """计算两个边界框中心点的归一化距离"""
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b

    acx, acy = ax1 + aw / 2, ay1 + ah / 2
    bcx, bcy = bx1 + bw / 2, by1 + bh / 2

    avg_w = (aw + bw) / 2
    avg_h = (ah + bh) / 2

    if avg_w <= 0 or avg_h <= 0:
        return float('inf')

    dx = (acx - bcx) / avg_w
    dy = (acy - bcy) / avg_h

    return float(np.sqrt(dx * dx + dy * dy))


def compute_iou_matrix(detections: List[Box], tracks: List[Box]) -> np.ndarray:
    """计算检测框和跟踪框之间的IOU矩阵"""
    n_dets = len(detections)
    n_tracks = len(tracks)

    if n_dets == 0 or n_tracks == 0:
        return np.zeros((n_dets, n_tracks))

    iou_matrix = np.zeros((n_dets, n_tracks))
    for i, det in enumerate(detections):
        for j, track in enumerate(tracks):
            iou_matrix[i, j] = iou(det, track)

    return iou_matrix


class SimpleKalmanFilter:
    """简化的卡尔曼滤波器用于边界框平滑"""

    def __init__(self, process_noise: float = 0.03, measurement_noise: float = 0.02):
        self.process_noise = process_noise
        self.measurement_noise = measurement_noise
        self.state = None
        self.covariance = None

    def init(self, bbox: Box):
        """初始化滤波器状态"""
        x, y, w, h = bbox
        self.state = np.array([x, y, w, h, 0, 0, 0, 0], dtype=np.float32)
        self.covariance = np.eye(8, dtype=np.float32) * 100

    def predict(self) -> Box:
        """预测下一状态"""
        if self.state is None:
            return (0, 0, 0, 0)

        F = np.array([
            [1, 0, 0, 0, 1, 0, 0, 0],
            [0, 1, 0, 0, 0, 1, 0, 0],
            [0, 0, 1, 0, 0, 0, 1, 0],
            [0, 0, 0, 1, 0, 0, 0, 1],
            [0, 0, 0, 0, 1, 0, 0, 0],
            [0, 0, 0, 0, 0, 1, 0, 0],
            [0, 0, 0, 0, 0, 0, 1, 0],
            [0, 0, 0, 0, 0, 0, 0, 1]
        ], dtype=np.float32)

        Q = np.eye(8, dtype=np.float32) * self.process_noise

        self.state = F @ self.state
        self.covariance = F @ self.covariance @ F.T + Q

        return (int(self.state[0]), int(self.state[1]),
                int(self.state[2]), int(self.state[3]))

    def update(self, measurement: Box) -> Box:
        """更新状态"""
        if self.state is None:
            self.init(measurement)
            return measurement

        H = np.array([
            [1, 0, 0, 0, 0, 0, 0, 0],
            [0, 1, 0, 0, 0, 0, 0, 0],
            [0, 0, 1, 0, 0, 0, 0, 0],
            [0, 0, 0, 1, 0, 0, 0, 0]
        ], dtype=np.float32)

        R = np.eye(4, dtype=np.float32) * self.measurement_noise

        z = np.array(measurement, dtype=np.float32)
        y = z - H @ self.state
        S = H @ self.covariance @ H.T + R
        K = self.covariance @ H.T @ np.linalg.inv(S)

        self.state = self.state + K @ y
        self.covariance = (np.eye(8, dtype=np.float32) - K @ H) @ self.covariance

        return (int(self.state[0]), int(self.state[1]),
                int(self.state[2]), int(self.state[3]))


class IOUTracker:
    """基于IOU的轻量级跟踪器 - 减少ID切换"""

    def __init__(self, max_age: int = 3, min_hits: int = 1, iou_threshold: float = 0.25):
        self.max_age = max_age
        self.min_hits = min_hits
        self.iou_threshold = iou_threshold
        self.tracks = []
        self.track_id_counter = 0
        self.frame_count = 0

    def update(self, detections: List[Box]) -> List[Tuple[int, Box, int]]:
        """
        更新跟踪器
        返回: [(track_id, bbox, hits), ...]
        """
        self.frame_count += 1

        for track in self.tracks:
            track['age'] += 1
            if track.get('kalman'):
                track['predicted_bbox'] = track['kalman'].predict()

        if len(detections) > 0 and len(self.tracks) > 0:
            track_boxes = [t.get('predicted_bbox', t['bbox']) for t in self.tracks]
            iou_matrix = compute_iou_matrix(detections, track_boxes)

            matched_indices = []
            used_dets = set()
            used_tracks = set()

            flat_indices = np.argsort(-iou_matrix.ravel())
            for flat_idx in flat_indices:
                det_idx = int(flat_idx // iou_matrix.shape[1])
                track_idx = int(flat_idx % iou_matrix.shape[1])
                if det_idx in used_dets or track_idx in used_tracks:
                    continue
                if iou_matrix[det_idx, track_idx] < self.iou_threshold:
                    continue
                matched_indices.append((det_idx, track_idx))
                used_dets.add(det_idx)
                used_tracks.add(track_idx)
        else:
            matched_indices = []
            used_dets = set()
            used_tracks = set()

        for det_idx, track_idx in matched_indices:
            track = self.tracks[track_idx]
            track['bbox'] = detections[det_idx]
            track['hits'] += 1
            track['age'] = 0
            if track.get('kalman'):
                track['bbox'] = track['kalman'].update(detections[det_idx])

        for i, det in enumerate(detections):
            if i not in used_dets:
                kalman = SimpleKalmanFilter()
                kalman.init(det)
                self.tracks.append({
                    'id': self.track_id_counter,
                    'bbox': det,
                    'predicted_bbox': det,
                    'hits': 1,
                    'age': 0,
                    'kalman': kalman
                })
                self.track_id_counter += 1

        self.tracks = [t for t in self.tracks if t['age'] <= self.max_age]

        results = []
        for track in self.tracks:
            if track['hits'] >= self.min_hits or track['age'] == 0:
                results.append((track['id'], track['bbox'], track['hits']))

        return results


def horizontal_overlap_ratio(a: Box, b: Box) -> float:
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    overlap = max(0, min(ax1 + aw, bx1 + bw) - max(ax1, bx1))
    return overlap / max(1.0, float(min(aw, bw)))


def same_person_face_duplicate(a: Box, b: Box) -> bool:
    """
    判断两个检测框是否更像同一人重复检（尤其低头时：脸区 + 头顶/发顶）。
    """
    iv = iou(a, b)
    if iv >= 0.12:
        return True
    if center_distance(a, b) < 0.58:
        return True

    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    acy = ay1 + ah / 2.0
    bcy = by1 + bh / 2.0
    horiz_ov = horizontal_overlap_ratio(a, b)
    dy = abs(acy - bcy)
    avg_h = (ah + bh) / 2.0
    # 低头：上下叠在同一竖条带内
    if horiz_ov >= 0.40 and dy < avg_h * 1.65:
        return True
    # 一大一小、水平重叠（小脸误检）
    area_a = aw * ah
    area_b = bw * bh
    if horiz_ov >= 0.35:
        small, large = (a, b) if area_a < area_b else (b, a)
        if (small[2] * small[3]) < (large[2] * large[3]) * 0.55:
            return True
    return False


def collapse_same_person_face_boxes(boxes: List[Box]) -> List[Box]:
    """合并同一人重复人脸框，保留面积最大者。"""
    if len(boxes) < 2:
        return list(boxes)

    ordered = sorted((tuple(map(int, b)) for b in boxes), key=lambda b: b[2] * b[3], reverse=True)
    kept: List[Box] = []
    for box in ordered:
        if any(same_person_face_duplicate(box, prev) for prev in kept):
            continue
        kept.append(box)
    return kept


def deduplicate_boxes(raw_boxes, iou_threshold: float = 0.35) -> List[Box]:
    if raw_boxes is None or len(raw_boxes) == 0:
        return []

    boxes = [tuple(map(int, b)) for b in raw_boxes]
    boxes.sort(key=lambda x: x[2] * x[3], reverse=True)

    kept: List[Box] = []
    for box in boxes:
        if all(iou(box, k) < iou_threshold for k in kept):
            kept.append(box)
    return kept


def merge_nearby_boxes(boxes, center_dist_ratio: float = 0.35) -> List[Box]:
    if not boxes:
        return []

    remaining = [tuple(map(int, b)) for b in boxes]
    merged: List[Box] = []

    while remaining:
        bx = remaining.pop(0)
        cx = bx[0] + bx[2] / 2.0
        cy = bx[1] + bx[3] / 2.0
        base_size = max(bx[2], bx[3])

        group = [bx]
        rest = []
        for other in remaining:
            ocx = other[0] + other[2] / 2.0
            ocy = other[1] + other[3] / 2.0
            dist = ((cx - ocx) ** 2 + (cy - ocy) ** 2) ** 0.5
            threshold = center_dist_ratio * max(base_size, max(other[2], other[3]))
            if dist <= threshold:
                group.append(other)
            else:
                rest.append(other)
        remaining = rest

        if len(group) == 1:
            merged.append(group[0])
            continue

        x1 = min(g[0] for g in group)
        y1 = min(g[1] for g in group)
        x2 = max(g[0] + g[2] for g in group)
        y2 = max(g[1] + g[3] for g in group)
        merged.append((int(x1), int(y1), int(x2 - x1), int(y2 - y1)))

    return merged


def filter_boxes_by_geometry(boxes, image_shape) -> List[Box]:
    if not boxes:
        return []

    img_h, img_w = image_shape[:2]
    img_area = img_h * img_w
    min_area = max(900, int(img_area * 0.002))
    max_area = int(img_area * 0.7)

    filtered: List[Box] = []
    for x, y, w, h in boxes:
        if w <= 0 or h <= 0:
            continue
        area = w * h
        if area < min_area or area > max_area:
            continue
        ratio = w / float(h)
        if ratio < 0.55 or ratio > 1.75:
            continue
        filtered.append((x, y, w, h))
    return filtered


def stabilize_face_boxes(raw_boxes, image_shape) -> List[Box]:
    boxes = deduplicate_boxes(raw_boxes, iou_threshold=0.35)
    boxes = merge_nearby_boxes(boxes, center_dist_ratio=0.35)
    boxes = deduplicate_boxes(boxes, iou_threshold=0.4)
    boxes = collapse_same_person_face_boxes(boxes)
    boxes = filter_boxes_by_geometry(boxes, image_shape)
    boxes.sort(key=lambda b: b[2] * b[3], reverse=True)
    return boxes
