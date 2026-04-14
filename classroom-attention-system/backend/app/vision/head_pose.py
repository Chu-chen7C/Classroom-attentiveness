"""Heuristic head pose / gaze state from face ROI (used with Haar eyes + full-frame cues)."""
from typing import Any, Dict, Optional

import cv2
import numpy as np


def analyze_attention_state(
    face_region: np.ndarray,
    full_image: Optional[np.ndarray] = None,
    face_box: Optional[Dict[str, Any]] = None,
    cascade_eye=None,
) -> dict:
    """
    Analyze attention-related state from a face crop.
    cascade_eye: optional cv2.CascadeClassifier for eye sub-windows.
    """
    if len(face_region.shape) == 3:
        gray = cv2.cvtColor(face_region, cv2.COLOR_BGR2GRAY)
    else:
        gray = face_region.copy()

    h, w = gray.shape[:2]

    blur_val = cv2.Laplacian(gray, cv2.CV_64F).var()
    mean_intensity = np.mean(gray)

    aspect_ratio = w / float(h) if h > 0 else 1.0
    eye_count = 0
    if cascade_eye is not None and h > 30 and w > 30:
        upper = gray[0:int(h * 0.6), :]
        eyes = cascade_eye.detectMultiScale(
            upper,
            scaleFactor=1.12,
            minNeighbors=4,
            minSize=(10, 10),
        )
        eye_count = len(eyes)

    state_type = 'looking_forward'
    attention_score = 8.5
    details: Dict[str, Any] = {}

    if eye_count == 0 and blur_val < 180:
        state_type = 'eyes_closed_both'
        attention_score = 1.5
        details['reason'] = '双眼闭合'
    elif eye_count == 1 and blur_val < 220:
        state_type = 'eyes_closed_single'
        attention_score = 3.5
        details['reason'] = '单眼闭合'
    elif blur_val > 300:
        state_type = 'frowning'
        attention_score = 4.0
        details['reason'] = '皱眉'
    elif aspect_ratio > 1.35:
        state_type = 'mouth_open'
        attention_score = 6.0
        details['reason'] = '张嘴'
    elif aspect_ratio < 0.70:
        state_type = 'head_down'
        attention_score = 1.5
        details['reason'] = '低头'
    elif mean_intensity < 80:
        state_type = 'low_light'
        attention_score = 5.0
        details['reason'] = '光线不足'
    else:
        if full_image is not None and face_box is not None:
            img_h, img_w = full_image.shape[:2]
            face_x = face_box.get('x', 0)
            face_y = face_box.get('y', 0)
            face_w = face_box.get('width', 0)
            face_h = face_box.get('height', 0)

            vertical_ratio = (face_y + face_h / 2) / img_h if img_h > 0 else 0.5

            horizontal_center = face_x + face_w / 2
            img_center_x = img_w / 2
            horizontal_offset = abs(horizontal_center - img_center_x) / (img_w / 2) if img_w > 0 else 0

            if vertical_ratio > 0.72:
                state_type = 'head_down'
                attention_score = 2.0
                details['reason'] = '低头严重'
            elif vertical_ratio < 0.28:
                state_type = 'head_up'
                attention_score = 6.0
                details['reason'] = '抬头偏高'
            elif horizontal_offset > 0.30:
                if horizontal_center < img_center_x:
                    state_type = 'looking_left'
                    attention_score = 5.5
                    details['reason'] = '向左看'
                else:
                    state_type = 'looking_right'
                    attention_score = 5.5
                    details['reason'] = '向右看'
            else:
                state_type = 'looking_forward'
                attention_score = 9.0
                details['reason'] = '正常注视前方'
        else:
            state_type = 'looking_forward'
            attention_score = 9.0
            details['reason'] = '正常'

    return {
        'state': state_type,
        'attentionScore': round(float(attention_score), 2),
        'details': details,
        'blurValue': round(float(blur_val), 2),
        'aspectRatio': round(float(aspect_ratio), 3),
        'intensity': round(float(mean_intensity), 1),
        'eyeCount': int(eye_count),
        'eyeStatus': 'both_closed' if state_type == 'eyes_closed_both' else (
            'single_closed' if state_type == 'eyes_closed_single' else 'open'
        ),
    }
