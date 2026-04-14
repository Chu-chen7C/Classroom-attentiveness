"""Vision pipeline helpers (camera IO, geometry, head pose heuristics)."""

from app.vision.camera_read import decode_base64_bgr, open_video_capture
from app.vision.geometry import (
    iou,
    deduplicate_boxes,
    merge_nearby_boxes,
    filter_boxes_by_geometry,
    stabilize_face_boxes,
)
from app.vision.head_angles import estimate_head_pose_degrees

__all__ = [
    'decode_base64_bgr',
    'open_video_capture',
    'iou',
    'deduplicate_boxes',
    'merge_nearby_boxes',
    'filter_boxes_by_geometry',
    'stabilize_face_boxes',
    'estimate_head_pose_degrees',
]
