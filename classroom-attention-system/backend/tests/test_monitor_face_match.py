"""监控人脸候选与稳定化框 IoU 对齐。"""
from app.services.face_service import _match_candidate_meta


def test_match_candidate_meta_iou_offset():
    candidates = [
        {'x': 100, 'y': 80, 'width': 60, 'height': 72, 'yunet_confidence': 0.55},
    ]
    # 稳定化后框略偏移，精确坐标匹配会失败，IoU 仍可对齐
    meta = _match_candidate_meta(candidates, (108, 86, 58, 70))
    assert meta is not None
    assert meta['yunet_confidence'] == 0.55


def test_match_candidate_meta_rejects_far_box():
    candidates = [
        {'x': 100, 'y': 80, 'width': 60, 'height': 72, 'yunet_confidence': 0.55},
    ]
    meta = _match_candidate_meta(candidates, (300, 300, 60, 72))
    assert meta is None
