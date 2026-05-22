"""Camera / video / base64 frame ingestion."""
import base64
import logging
import re
from typing import Optional, Union, Tuple

import cv2
import numpy as np

logger = logging.getLogger(__name__)

# 最大允许图像大小 (10MB)
MAX_IMAGE_SIZE = 10 * 1024 * 1024

# 支持的图像格式（放宽MIME类型检查）
SUPPORTED_IMAGE_FORMATS = frozenset({
    'jpeg', 'jpg', 'png', 'gif', 'webp', 'bmp', 'tiff', 'tif', 'ico'
})


class DecodeError(Exception):
    """图像解码错误基类"""
    pass


class InvalidBase64Error(DecodeError):
    """Base64格式错误"""
    pass


class ImageTooLargeError(DecodeError):
    """图像大小超出限制"""
    pass


class UnsupportedFormatError(DecodeError):
    """不支持的图像格式"""
    pass


def _validate_base64(base64_str: str) -> Tuple[bool, str, Optional[str]]:
    """
    验证Base64字符串的合法性
    返回: (是否有效, 错误信息, 错误类型)
    """
    if not base64_str or not isinstance(base64_str, str):
        return False, "输入为空或类型错误", "INVALID_INPUT"

    # 移除data URL前缀
    if ',' in base64_str:
        header, base64_str = base64_str.split(',', 1)
        # 放宽MIME类型检查，允许更多格式
        mime_match = re.match(r'^data:image/(\w+)', header, re.IGNORECASE)
        if not mime_match:
            return False, "无效的图像MIME类型", "UNSUPPORTED_FORMAT"
        img_format = mime_match.group(1).lower()
        if img_format not in SUPPORTED_IMAGE_FORMATS:
            logger.warning(f'[camera_read] 非标准图像格式: {img_format}，尝试继续解码')
            # 不阻止，仅警告，让OpenCV尝试解码

    # 放宽Base64字符集检查，允许空白字符
    base64_clean = re.sub(r'\s', '', base64_str)
    if not re.match(r'^[A-Za-z0-9+/]*={0,2}$', base64_clean):
        return False, "Base64字符串包含非法字符", "INVALID_BASE64"

    # 检查长度（估算解码后大小）
    decoded_size = len(base64_clean) * 3 // 4
    if decoded_size > MAX_IMAGE_SIZE:
        return False, f"图像大小超过限制({MAX_IMAGE_SIZE // 1024 // 1024}MB)", "IMAGE_TOO_LARGE"

    return True, "", None


def decode_base64_bgr(base64_str: str) -> Optional[np.ndarray]:
    """
    Decode a data-URL or raw base64 JPEG/PNG payload to BGR uint8.
    放宽校验，使用实际解码结果验证图像有效性。
    """
    # 预检Base64合法性
    is_valid, error_msg, error_type = _validate_base64(base64_str)
    if not is_valid:
        logger.error('[camera_read] validation failed: %s (type=%s)', error_msg, error_type)
        return None

    try:
        if ',' in base64_str:
            base64_str = base64_str.split(',', 1)[1]

        # 移除空白字符
        base64_clean = re.sub(r'\s', '', base64_str)

        try:
            img_bytes = base64.b64decode(base64_clean, validate=True)
        except Exception as e:
            logger.error('[camera_read] Base64解码失败: %s', e)
            return None

        nparr = np.frombuffer(img_bytes, np.uint8)
        image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if image is None or image.size == 0:
            logger.error('[camera_read] OpenCV无法解码图像数据')
            return None

        # 智能缩放：仅在超出模型最大输入时进行中心裁剪或等比压缩
        max_dim = 4096
        h, w = image.shape[:2]

        if h > max_dim or w > max_dim:
            logger.warning('[camera_read] image too large: %dx%d, smart resizing', w, h)

            # 计算缩放比例，保持宽高比
            scale = max_dim / max(h, w)
            new_w = int(w * scale)
            new_h = int(h * scale)

            # 使用INTER_AREA插值（适合缩小）
            image = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)
            logger.info('[camera_read] resized to %dx%d', new_w, new_h)

        return image

    except MemoryError:
        logger.error('[camera_read] 内存不足，无法解码图像')
        return None
    except Exception as e:
        logger.error('[camera_read] decode failed: %s', e)
        return None


def decode_bytes_bgr(img_bytes: bytes) -> Optional[np.ndarray]:
    """
    Decode raw image bytes (jpeg/png/...) to BGR uint8.
    """
    if not img_bytes or not isinstance(img_bytes, (bytes, bytearray)):
        return None

    if len(img_bytes) > MAX_IMAGE_SIZE:
        logger.error('[camera_read] image too large: %d bytes', len(img_bytes))
        return None

    try:
        nparr = np.frombuffer(img_bytes, np.uint8)
        image = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if image is None or image.size == 0:
            logger.error('[camera_read] OpenCV无法解码图像数据(bytes)')
            return None

        max_dim = 4096
        h, w = image.shape[:2]
        if h > max_dim or w > max_dim:
            logger.warning('[camera_read] image too large: %dx%d, smart resizing', w, h)
            scale = max_dim / max(h, w)
            new_w = int(w * scale)
            new_h = int(h * scale)
            image = cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)
            logger.info('[camera_read] resized to %dx%d', new_w, new_h)
        return image
    except MemoryError:
        logger.error('[camera_read] 内存不足，无法解码图像(bytes)')
        return None
    except Exception as e:
        logger.error('[camera_read] decode bytes failed: %s', e)
        return None


def decode_payload_bgr(payload: Union[str, bytes, bytearray]) -> Optional[np.ndarray]:
    """
    Decode either base64 string payload or raw bytes payload.
    """
    if isinstance(payload, str):
        return decode_base64_bgr(payload)
    if isinstance(payload, (bytes, bytearray)):
        return decode_bytes_bgr(bytes(payload))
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
