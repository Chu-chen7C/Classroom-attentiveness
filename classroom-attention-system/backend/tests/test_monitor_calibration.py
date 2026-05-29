"""monitor.calibration 单元测试。"""
from app.services.monitor.calibration import (
    apply_startup_calibration_profile,
    get_calibration,
    update_calibration,
)


def test_get_calibration_has_profile():
    payload = get_calibration()
    assert 'profile' in payload
    assert 'min_match_confidence' in payload


def test_update_calibration_manual_float():
    before = get_calibration()['min_match_confidence']
    updated = update_calibration({'min_match_confidence': before + 0.01})
    assert updated['min_match_confidence'] == before + 0.01
    assert updated['profile'] == 'manual'


def test_apply_startup_profile():
    apply_startup_calibration_profile()
    payload = get_calibration()
    assert payload['profile'] in ('classroom_near', 'classroom_mid', 'classroom_far', 'manual')
