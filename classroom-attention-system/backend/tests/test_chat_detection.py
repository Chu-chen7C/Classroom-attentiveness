"""Tests for side-view / chat behavior detection heuristics."""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.vision.head_orientation import (
    classify_head_orientation,
    harmonize_monitor_output,
    is_chat_like,
    resolve_side_state_from_yaw,
)
from app.vision.head_angles import estimate_head_pose_degrees


def test_classify_side_view_at_lower_yaw():
    state, score, _reason = classify_head_orientation(
        aspect_ratio=1.1,
        pitch_deg=5.0,
        yaw_deg=20.0,
        pose_flags={'poseReliable': True, 'headDownPose': False, 'headUpPose': False},
    )
    assert state in ('looking_left', 'looking_right')
    assert score < 8.0


def test_harmonize_keeps_chat_when_score_high():
    out = harmonize_monitor_output(
        state_type='looking_right',
        attention_score=8.5,
        attention_level='high',
        behavior_cls='左右聊天',
        chat_side_confirmed=True,
    )
    assert out['state_type'] == 'looking_right'
    assert out['behavior_cls'] == '左右聊天'
    assert out['head_orientation'] == '侧视'
    assert out['attention_score'] <= 5.5


def test_is_chat_like():
    assert is_chat_like(state_type='looking_forward', behavior_cls='左右聊天')
    assert is_chat_like(state_type='looking_left', behavior_cls=None)
    assert not is_chat_like(state_type='looking_forward', behavior_cls='认真听课')


def test_pose_yaw_from_keypoints_side():
    # 鼻点明显偏右肩 → 负 yaw（向左看同学）
    kps = [[0, 0]] * 17
    kps[0] = [40, 50]   # nose left of shoulder center
    kps[5] = [80, 60]
    kps[6] = [120, 60]
    kps[1] = [35, 48]
    kps[2] = [45, 48]
    _, yaw, _ = estimate_head_pose_degrees(kps)
    assert yaw is not None
    side = resolve_side_state_from_yaw(yaw)
    assert side == 'looking_left'
