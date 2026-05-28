"""Frame quality gate for occluded camera."""

import numpy as np

from app.vision.frame_quality import assess_monitor_frame, validate_face_detection


def test_uniform_occluded_frame_rejected():
    img = np.full((480, 640, 3), 120, dtype=np.uint8)
    q = assess_monitor_frame(img)
    assert q['acceptable'] is False
    assert q['reason'] in ('uniform_scene', 'camera_occluded', 'out_of_focus')


def test_normal_frame_acceptable():
    rng = np.random.default_rng(0)
    img = rng.integers(0, 255, (480, 640, 3), dtype=np.uint8)
    q = assess_monitor_frame(img)
    assert q['acceptable'] is True


def test_low_yunet_face_rejected():
    img = np.random.default_rng(1).integers(0, 255, (200, 200, 3), dtype=np.uint8)
    ok = validate_face_detection(
        img,
        (40, 40, 80, 100),
        yunet_confidence=0.25,
        has_landmarks=True,
    )
    assert ok['valid'] is False


def test_overexposed_webcam_frame_acceptable():
    """过曝/低对比摄像头画面不应被全帧门控误杀（日志中 mean~235 std~2.7 lap~1.2）。"""
    img = np.full((450, 800, 3), 235, dtype=np.uint8)
    q = assess_monitor_frame(img)
    assert q['acceptable'] is True
    assert q['reason'] == 'ok'


def test_relaxed_face_accepts_smaller_blur():
    img = np.random.default_rng(2).integers(0, 255, (240, 240, 3), dtype=np.uint8)
    ok = validate_face_detection(
        img,
        (50, 50, 90, 110),
        yunet_confidence=0.40,
        has_landmarks=False,
        relaxed=True,
    )
    assert ok['valid'] is True
