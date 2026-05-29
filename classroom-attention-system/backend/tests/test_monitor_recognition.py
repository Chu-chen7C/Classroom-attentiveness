"""monitor.recognition 单元测试。"""
import numpy as np

from app.services.monitor.recognition import (
    parse_registered_templates,
    recognition_threshold_for_dim,
    recognize_face_from_features,
)


def test_parse_registered_templates_csv():
    vecs, weights = parse_registered_templates('1.0,2.0,3.0')
    assert len(vecs) == 1
    assert vecs[0] == [1.0, 2.0, 3.0]
    assert weights == [1.0]


def test_parse_registered_templates_json():
    payload = '{"prototype":[1,0,0],"templates":[{"vector":[0,1,0],"quality":0.9}]}'
    vecs, weights = parse_registered_templates(payload)
    assert len(vecs) == 2
    assert weights[1] == 0.9


def test_recognition_threshold_small_dim():
    thr = recognition_threshold_for_dim(128)
    assert 0.30 <= thr <= 0.55


def test_recognize_single_gallery_match():
    a = [1.0, 0.0, 0.0]
    b = [0.0, 1.0, 0.0]
    result = recognize_face_from_features(a, [a, b])
    assert result['matched'] is True
    assert result['matchIndex'] == 0


def test_recognize_rejects_far_vector():
    query = [1.0, 0.0, 0.0]
    gallery = ['0.0,1.0,0.0', '0.0,0.0,1.0']
    result = recognize_face_from_features(query, gallery, distance_threshold=0.35)
    assert result['matched'] is False
