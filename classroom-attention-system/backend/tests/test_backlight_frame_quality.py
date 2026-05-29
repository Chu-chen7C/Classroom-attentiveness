"""逆光场景帧质量评估。"""
import numpy as np

from app.vision.frame_quality import assess_monitor_frame


def _make_backlight_frame(h=240, w=320):
    img = np.full((h, w, 3), 230, dtype=np.uint8)
    cy0, cy1 = h // 4, 3 * h // 4
    cx0, cx1 = w // 4, 3 * w // 4
    img[cy0:cy1, cx0:cx1] = 90
    return img


def test_backlight_frame_acceptable():
    frame = _make_backlight_frame()
    result = assess_monitor_frame(frame)
    assert result['acceptable'] is True
    assert result['metrics'].get('backlight') is True
