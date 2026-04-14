"""
Approximate head pitch / yaw / roll (degrees) from Ultralytics COCO-17 pose keypoints.
Not a clinical head pose estimator — stable enough for classroom analytics + SQL storage.
"""
from __future__ import annotations

import math
from typing import Any, List, Optional, Tuple


def _pt(keypoints: List[Any], idx: int) -> Optional[Tuple[float, float]]:
    if not keypoints or idx >= len(keypoints):
        return None
    p = keypoints[idx]
    if p is None or len(p) < 2:
        return None
    try:
        x, y = float(p[0]), float(p[1])
    except (TypeError, ValueError):
        return None
    if abs(x) < 1e-6 and abs(y) < 1e-6:
        return None
    return x, y


def estimate_head_pose_degrees(keypoints: List[Any]) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """
    COCO order: 0 nose, 1 L-eye, 2 R-eye, 3 L-ear, 4 R-ear, 5 L-shoulder, 6 R-shoulder, ...
    Returns (pitch_deg, yaw_deg, roll_deg); any component may be None if not estimable.
    """
    nose = _pt(keypoints, 0)
    ls = _pt(keypoints, 5)
    rs = _pt(keypoints, 6)
    if nose is None or ls is None or rs is None:
        return None, None, None

    sx = (ls[0] + rs[0]) / 2.0
    sy = (ls[1] + rs[1]) / 2.0
    sh_w = max(abs(rs[0] - ls[0]), 35.0)

    nx, ny = nose[0], nose[1]
    dx = nx - sx
    yaw_rad = math.atan2(dx, sh_w * 0.88)
    yaw_deg = max(-88.0, min(88.0, math.degrees(yaw_rad) * 1.38))

    dy = ny - sy
    pitch_rad = math.atan2(dy, sh_w * 0.92)
    pitch_deg = max(-80.0, min(80.0, math.degrees(pitch_rad) * 1.22))

    le = _pt(keypoints, 1)
    re = _pt(keypoints, 2)
    roll_deg: Optional[float] = None
    if le is not None and re is not None:
        roll_rad = math.atan2(re[1] - le[1], (re[0] - le[0]) + 1e-6)
        roll_deg = max(-55.0, min(55.0, math.degrees(roll_rad)))

    return (
        round(pitch_deg, 3),
        round(yaw_deg, 3),
        round(roll_deg, 3) if roll_deg is not None else None,
    )
