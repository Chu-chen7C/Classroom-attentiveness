"""Phase B: classroom behavior detector service tests."""
import sys
from pathlib import Path

import numpy as np

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.services.classroom_behavior_detect_service import (
    match_detections_to_person,
    merge_into_pose_flags,
    CLASS_TO_FLAGS,
)
from app.vision.writing_state import evaluate_writing_frame


def test_match_detections_to_person_pen_book():
    person = (100, 50, 200, 300)
    dets = [
        {'class': 'pen', 'bbox': [150, 200, 30, 20], 'confidence': 0.8},
        {'class': 'book', 'bbox': [160, 220, 80, 60], 'confidence': 0.7},
        {'class': 'raise_hand', 'bbox': [120, 40, 50, 80], 'confidence': 0.9},
    ]
    flags = match_detections_to_person(person, dets)
    assert flags['penNear'] is True
    assert flags['bookNear'] is True
    assert flags['handRaiseDetect'] is True


def test_merge_into_pose_flags():
    pose = {'handRaised': False, 'poseReliable': True}
    det = {'handRaiseDetect': True, 'bookNear': True, 'penNear': True, 'hand_raise_score': 0.8}
    merged = merge_into_pose_flags(pose, det)
    assert merged['handRaised'] is True
    assert merged['behaviorDetect']['bookNear'] is True


def test_writing_with_pen_book_detection():
    keypoints = [[0, 0]] * 17
    keypoints[5] = [10, 60]
    keypoints[6] = [30, 60]
    keypoints[9] = [20, 180]
    keypoints[10] = [25, 182]
    ev = evaluate_writing_frame(
        1,
        keypoints,
        (0, 0, 100, 220),
        pitch_deg=20.0,
        pose_flags={'headDownPose': True, 'poseReliable': True},
        detection_flags={'penNear': True, 'bookNear': True},
        write_motion_ema=0.05,
    )
    assert ev['pen_near'] is True
    assert ev['writing_frame_score'] > 0.45


def test_class_to_flags_coverage():
    assert 'pen' in CLASS_TO_FLAGS
    assert 'book' in CLASS_TO_FLAGS
