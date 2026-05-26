"""行为证据：骨架优先、笔/手机硬约束."""

from app.vision.behavior_evidence import (
    apply_pose_first_head_down_gate,
    chat_side_frame_evidence,
    head_down_timer_evidence,
)
from app.vision.writing_state import confirm_writing, evaluate_writing_frame


def test_pose_first_blocks_geo_only_head_down():
    geo = apply_pose_first_head_down_gate(
        True,
        pitch_deg=5.0,
        pose_flags={
            'poseReliable': True,
            'headUpPose': True,
            'headDownPose': False,
        },
    )
    assert geo is False


def test_chat_requires_yaw_when_pose_reliable():
    assert not chat_side_frame_evidence(
        behavior_cls='左右聊天',
        yaw_deg=3.0,
        pose_flags={'poseReliable': True, 'turningHeadPose': False},
        det_flags={},
    )
    assert chat_side_frame_evidence(
        behavior_cls='其他行为',
        yaw_deg=22.0,
        pose_flags={'poseReliable': True},
        det_flags={},
    )


def test_writing_requires_pen_by_default():
    ev = evaluate_writing_frame(
        1,
        [(0, 0)] * 17,
        (10, 10, 200, 300),
        pitch_deg=18.0,
        pose_flags={'poseReliable': True, 'headDownPose': True},
        detection_flags={'penNear': False, 'bookNear': True},
    )
    assert ev.get('pen_required') is True
    assert ev.get('writing_frame_active') is False
    assert not confirm_writing(1, 2.0, ev)


def test_head_down_timer_uses_pose_pitch():
    assert head_down_timer_evidence(
        pitch_deg=20.0,
        pose_flags={'poseReliable': True, 'headDownPose': True},
        geo_head_down=False,
    )
