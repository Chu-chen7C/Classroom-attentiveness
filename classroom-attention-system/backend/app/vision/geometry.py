"""Face / head box geometry helpers (NMS, filtering, stabilization)."""
from typing import List, Tuple

Box = Tuple[int, int, int, int]


def iou(a: Box, b: Box) -> float:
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
    boxes = filter_boxes_by_geometry(boxes, image_shape)
    boxes.sort(key=lambda b: b[2] * b[3], reverse=True)
    return boxes
