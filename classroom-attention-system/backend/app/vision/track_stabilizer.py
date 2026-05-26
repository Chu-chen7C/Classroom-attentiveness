"""
Per-person track assignment and behavior/state temporal stabilization.

Reduces cross-person mixing when multiple faces are close or tracks swap IDs.
"""
from __future__ import annotations

from collections import Counter, deque
from typing import Any, Deque, Dict, List, Optional, Tuple

from app.config import Config
from app.vision.geometry import iou


def _cfg_float(name: str, default: float) -> float:
    return float(getattr(Config, name, default))


def _cfg_int(name: str, default: int) -> int:
    return int(getattr(Config, name, default))


def _center(bbox: Tuple[int, int, int, int]) -> Tuple[float, float]:
    x, y, w, h = bbox
    return x + w / 2.0, y + h / 2.0


def _track_match_score(
    face_bbox: Tuple[int, int, int, int],
    track_bbox: Tuple[int, int, int, int],
) -> float:
    iou_v = iou(face_bbox, track_bbox)
    bcx, bcy = _center(face_bbox)
    tcx, tcy = _center(track_bbox)
    center_dist = ((bcx - tcx) ** 2 + (bcy - tcy) ** 2) ** 0.5
    norm = max(1.0, max(face_bbox[2], face_bbox[3], track_bbox[2], track_bbox[3]))
    proximity = max(0.0, 1.0 - center_dist / (norm * 1.85))
    return iou_v * 0.78 + proximity * 0.22


def assign_tracks_exclusive(
    face_bboxes: List[Tuple[int, int, int, int]],
    tracks: Dict[int, Dict[str, Any]],
    next_id: int,
    now_ts: float,
    *,
    track_ttl_sec: float = 8.0,
    match_thr: float = 0.32,
) -> Tuple[Dict[int, int], int]:
    """
    One-to-one face↔track assignment for the current frame.
    Returns (face_index -> track_id, updated next_id).
    """
    active: List[Tuple[int, Dict[str, Any]]] = []
    for tid, tr in list(tracks.items()):
        if (now_ts - float(tr.get('last_seen', 0.0))) > track_ttl_sec:
            continue
        tb = tr.get('bbox')
        if tb:
            active.append((int(tid), tr))

    candidates: List[Tuple[float, int, int]] = []
    for fi, fb in enumerate(face_bboxes):
        bx = tuple(map(int, fb))
        for tid, tr in active:
            tb = tuple(map(int, tr['bbox']))
            sc = _track_match_score(bx, tb)
            if sc > 0.05:
                candidates.append((sc, fi, tid))

    candidates.sort(key=lambda x: x[0], reverse=True)
    face_to_tid: Dict[int, int] = {}
    used_faces: set = set()
    used_tracks: set = set()

    for sc, fi, tid in candidates:
        if sc < match_thr or fi in used_faces or tid in used_tracks:
            continue
        used_faces.add(fi)
        used_tracks.add(tid)
        face_to_tid[fi] = tid
        tracks[tid]['last_seen'] = now_ts

    for fi, fb in enumerate(face_bboxes):
        if fi in face_to_tid:
            continue
        tid = int(next_id)
        next_id += 1
        bx = tuple(map(int, fb))
        tracks[tid] = {
            'bbox': bx,
            'eye_history': [],
            'last_seen': now_ts,
            'identity_cache': None,
            'track_id': tid,
            'state_locked': None,
            'behavior_locked': None,
        }
        face_to_tid[fi] = tid

    return face_to_tid, next_id


def _weighted_label_vote(
    samples: Deque[Tuple[str, float]],
) -> Tuple[str, float]:
    if not samples:
        return '其他行为', 0.0
    weights: Counter = Counter()
    conf_sum = 0.0
    n = 0
    for label, conf in samples:
        w = max(0.08, float(conf))
        weights[str(label)] += w
        conf_sum += float(conf)
        n += 1
    label = weights.most_common(1)[0][0]
    return label, round(conf_sum / max(1, n), 4)


def stabilize_behavior_label(
    track: Dict[str, Any],
    raw_label: Optional[str],
    raw_conf: Optional[float],
    *,
    window: Optional[int] = None,
    switch_ratio: float = 0.55,
) -> Tuple[Optional[str], Optional[float]]:
    """Per-track behavior_cls majority + hysteresis."""
    if not raw_label:
        locked = track.get('behavior_locked')
        if locked:
            return locked, track.get('behavior_locked_conf')
        return None, None

    win = window or _cfg_int('VISION_BEHAVIOR_STABILIZE_FRAMES', 7)
    buf: Deque[Tuple[str, float]] = track.get('behavior_cls_buf')
    if buf is None or buf.maxlen != win:
        buf = deque(maxlen=win)
        track['behavior_cls_buf'] = buf
    buf.append((str(raw_label), float(raw_conf or 0.5)))

    winner, avg_conf = _weighted_label_vote(buf)
    locked = track.get('behavior_locked')
    if locked and locked != winner:
        locked_w = sum(max(0.08, c) for lbl, c in buf if lbl == locked)
        total_w = sum(max(0.08, c) for _, c in buf)
        if total_w > 0 and locked_w / total_w >= (1.0 - switch_ratio):
            return locked, track.get('behavior_locked_conf', avg_conf)

    track['behavior_locked'] = winner
    track['behavior_locked_conf'] = avg_conf
    return winner, avg_conf


def stabilize_head_state_mode(
    states: List[str],
    prev_locked: Optional[str] = None,
) -> Tuple[str, str]:
    """Majority vote with hysteresis; head_down needs sustained evidence."""
    if not states:
        return 'looking_forward', 'looking_forward'

    down_n = sum(1 for s in states if s == 'head_down')
    if down_n >= max(2, int(len(states) * 0.33)):
        return 'head_down', 'head_down'

    counts = Counter(states)
    winner, _ = counts.most_common(1)[0]
    if prev_locked and counts.get(prev_locked, 0) >= max(2, int(len(states) * 0.38)):
        return prev_locked, prev_locked

    side_labels = ('looking_left', 'looking_right')
    side_n = sum(counts.get(s, 0) for s in side_labels)
    if side_n >= max(2, int(len(states) * 0.4)):
        for s in side_labels:
            if counts.get(s, 0) == max(counts.get(x, 0) for x in side_labels):
                return s, s

    return winner, winner


def face_center_inside_person(
    face_bbox: Tuple[int, int, int, int],
    person_bbox: Optional[Tuple[int, int, int, int]],
    *,
    min_iou: float = 0.05,
) -> bool:
    if person_bbox is None:
        return True
    fx, fy, fw, fh = face_bbox
    fc = (fx + fw / 2.0, fy + fh / 2.0)
    px, py, pw, ph = person_bbox
    if not (px <= fc[0] <= px + pw and py <= fc[1] <= py + ph):
        return iou(face_bbox, person_bbox) >= min_iou
    return True
