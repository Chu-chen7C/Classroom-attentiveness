"""Camera / video / base64 frame ingestion."""
import base64
import logging
from typing import Optional, Union

import cv2
import numpy as np

logger = logging.getLogger(__name__)


def decode_base64_bgr(base64_str: str) -> Optional[np.ndarray]:
    """Decode a data-URL or raw base64 JPEG/PNG payload to BGR uint8."""
    try:
        if ',' in base64_str:
            base64_str = base64_str.split(',', 1)[1]
        img_bytes = base64.b64decode(base64_str)
        nparr = np.frombuffer(img_bytes, np.uint8)
        image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if image is None or image.size == 0:
            return None
        return image
    except Exception as e:
        logger.error('[camera_read] decode failed: %s', e)
        return None


def open_video_capture(source: Union[str, int] = 0):
    """
    Open a camera index or video file path.
    Returns cv2.VideoCapture or None on failure.
    """
    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        return None
    return cap
