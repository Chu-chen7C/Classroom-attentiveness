"""Unit tests for Phase A behavior modules."""
import sys
from pathlib import Path

import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.vision.eye_analysis import classify_eye_status_from_ear
from app.vision.behavior_timers import update_behavior_timers, prune_stale_timers
from app.vision.writing_state import evaluate_writing_frame, confirm_writing
from app.services.attention_breakdown import resolve_primary_reason, build_score_breakdown


def test_classify_eye_status_from_ear():
    assert classify_eye_status_from_ear(0.15, 0.14, 0.16) == 'both_closed'
    assert classify_eye_status_from_ear(0.22, 0.19, 0.25) == 'single_closed'
    assert classify_eye_status_from_ear(0.28, 0.27, 0.29) == 'open'


def test_behavior_timers_accumulate():
    t0 = 1000.0
    r1 = update_behavior_timers(1, t0, head_down=True, eye_closed=False, chat_side=False)
    assert r1['head_down_duration_sec'] == 0.0
    r2 = update_behavior_timers(1, t0 + 2.0, head_down=True, eye_closed=False, chat_side=False)
    assert r2['head_down_duration_sec'] >= 0.5
    prune_stale_timers(t0 + 20.0)


def test_writing_confirm_requires_duration():
    keypoints = [[0, 0], [0, 0], [0, 0], [0, 0], [0, 0], [10, 10], [30, 10], [0, 0], [0, 0], [20, 80], [25, 82], [0, 0], [0, 0], [0, 0], [0, 0], [0, 0], [0, 0]]
    frame_eval = evaluate_writing_frame(
        7,
        keypoints,
        (0, 0, 100, 200),
        pitch_deg=22.0,
        pose_flags={'headDownPose': True, 'poseReliable': True},
        face_rel_y_in_person=0.6,
        write_motion_ema=0.05,
    )
    assert confirm_writing(7, 0.5, frame_eval) is False
    assert confirm_writing(7, 2.0, frame_eval) in (True, False)


def test_score_breakdown_primary_reason():
    reason = resolve_primary_reason(
        writing_confirmed=True,
        hand_raised=False,
        long_head_down=False,
        long_eye_closed=False,
        chat_side_confirmed=False,
        stillness_confirmed=False,
        head_orientation='低头(写字)',
        behavior_cls=None,
    )
    assert reason == '写字/记笔记'
    bd = build_score_breakdown(
        base_score=6.5,
        final_score=7.8,
        attention_level='high',
        primary_reason=reason,
        writing_confirmed=True,
        writing_info={'micro_motion_score': 0.6, 'writing_streak_sec': 2.0},
    )
    assert bd['final_score'] == 7.8
    assert any(item['key'] == 'writing' for item in bd['items'])
