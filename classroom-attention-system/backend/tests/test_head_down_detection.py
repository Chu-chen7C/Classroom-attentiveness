"""低头判定：躯干姿势 + 眼部不可见组合。"""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.vision.head_orientation import (
    is_head_down_evidence,
    is_trunk_head_down_pose,
    classify_head_orientation,
    infer_head_down_from_face_geometry,
)
from app.vision.eye_analysis import analyze_eyes


def test_trunk_and_eyes_not_detectable_is_head_down():
    pose = {
        'headDownPose': True,
        'poseReliable': True,
        'trunkBowPose': False,
    }
    assert is_trunk_head_down_pose(pose)
    assert is_head_down_evidence(
        pose_flags=pose,
        pitch_deg=12.0,
        eyes_not_detectable=True,
    )


def test_trunk_alone_counts_as_head_down():
    pose = {'headDownPose': True, 'poseReliable': True}
    assert is_head_down_evidence(pose_flags=pose, pitch_deg=8.0)


def test_infer_head_down_from_wide_face_box():
    assert infer_head_down_from_face_geometry(
        aspect_ratio=1.08,
        face_bbox=(100, 200, 180, 120),
        image_shape=(720, 1280),
    )


def test_harmonize_keeps_head_down_when_high_score():
    from app.vision.head_orientation import harmonize_monitor_output
    out = harmonize_monitor_output(
        state_type='head_down',
        attention_score=8.6,
        attention_level='high',
        behavior_cls='认真听课',
        pose_flags={'geoHeadDown': True, 'faceBbox': (0, 0, 120, 100), 'imageShape': (720, 1280)},
    )
    assert out['state_type'] == 'head_down'
    assert out['behavior_cls'] == '低头不看黑板'
    assert out['head_orientation'] == '低头'


def test_classify_head_down_when_trunk_and_eyes_nd():
    state, score, reason = classify_head_orientation(
        aspect_ratio=1.0,
        pitch_deg=8.0,
        pose_flags={'headDownPose': True, 'poseReliable': True},
        eyes_open=False,
        eyes_not_detectable=True,
    )
    assert state == 'head_down'
    assert score < 7.5
    assert '躯干' in reason or '低头' in reason


def test_analyze_eyes_marks_not_detectable_on_empty():
    import numpy as np
    empty = np.array([], dtype=np.uint8).reshape(0, 0, 3)
    result = analyze_eyes(empty, cascade_eye=None)
    assert result.get('eyes_not_detectable') is True
    assert result.get('eye_status') == 'not_detected'
