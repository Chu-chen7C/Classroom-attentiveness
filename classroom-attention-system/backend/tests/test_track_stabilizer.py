"""Per-person track assignment and behavior stabilization."""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.vision.track_stabilizer import (
    assign_tracks_exclusive,
    stabilize_behavior_label,
    stabilize_head_state_mode,
    face_center_inside_person,
)


def test_exclusive_assignment_no_shared_track():
    tracks = {
        1: {'bbox': (10, 10, 40, 40), 'last_seen': 100.0},
        2: {'bbox': (200, 10, 40, 40), 'last_seen': 100.0},
    }
    faces = [(12, 12, 38, 38), (205, 12, 38, 38)]
    mapping, _ = assign_tracks_exclusive(faces, tracks, 3, 100.5, match_thr=0.25)
    assert len(mapping) == 2
    assert mapping[0] != mapping[1]


def test_behavior_label_hysteresis():
    tr = {}
    l1, _ = stabilize_behavior_label(tr, '认真听课', 0.9)
    l2, _ = stabilize_behavior_label(tr, '认真听课', 0.88)
    assert l1 == '认真听课' and l2 == '认真听课'
    for _ in range(5):
        stabilize_behavior_label(tr, '左右聊天', 0.85)
    l6, _ = stabilize_behavior_label(tr, '左右聊天', 0.86)
    assert l6 == '左右聊天'


def test_head_down_state_needs_persistence():
    states = ['looking_forward', 'head_down', 'head_down', 'looking_forward']
    s, _ = stabilize_head_state_mode(states)
    assert s == 'head_down'


def test_face_must_overlap_person():
    face = (50, 50, 30, 30)
    person_far = (300, 300, 80, 120)
    assert not face_center_inside_person(face, person_far, min_iou=0.12)
