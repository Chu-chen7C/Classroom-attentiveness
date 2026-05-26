"""YOLO11 方案 A：配置与权重候选路径."""

import os


def test_pose_model_default_is_yolo11():
    from app.config import Config

    assert 'yolo11' in Config.VISION_POSE_MODEL.lower()
    assert Config.VISION_POSE_IMGSZ > 0


def test_pose_weight_candidates_include_local_models():
    from app.services import face_service as fs

    cands = fs._pose_weight_candidates()
    assert any('yolo11n-pose' in c for c in cands)
    back = fs.backend_dir()
    assert os.path.join(back, 'models', 'yolo11n-pose.pt') in cands
