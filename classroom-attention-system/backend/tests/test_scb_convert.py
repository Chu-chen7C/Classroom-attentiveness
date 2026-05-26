"""SCB 类名映射与 convert 脚本逻辑单元测试。"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from scb_mapping import (  # noqa: E402
    TARGET_CLASS_NAMES,
    map_source_class_id,
    map_source_class_name,
)
from convert_scb_dataset import _remap_label_file, ConvertStats  # noqa: E402


@pytest.mark.parametrize(
    'source,expected',
    [
        ('hand-raising', 'raise_hand'),
        ('Hand Raising', 'raise_hand'),
        ('write', 'pen'),
        ('read', 'book'),
        ('bow head', 'bow_head'),
        ('turn head', 'turn_head'),
        ('using the phone', 'phone'),
        ('leaning on the desk', 'sleep'),
        ('unknown_class_xyz', None),
    ],
)
def test_map_source_class_name(source: str, expected: str | None) -> None:
    assert map_source_class_name(source) == expected


def test_map_source_class_id_scb5_names() -> None:
    # SCB-Dataset5 常见类名片段
    names = [
        'hand-raising',
        'read',
        'write',
        'bow head',
        'turn head',
        'phone',
        'raise head',
        'sleeping on the desk',
    ]
    assert map_source_class_id(0, names) == TARGET_CLASS_NAMES.index('raise_hand')
    assert map_source_class_id(1, names) == TARGET_CLASS_NAMES.index('book')
    assert map_source_class_id(2, names) == TARGET_CLASS_NAMES.index('pen')


def test_remap_label_file() -> None:
    stats = ConvertStats()
    source_names = ['write', 'read', 'phone']
    with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False, encoding='utf-8') as f:
        f.write('0 0.5 0.5 0.1 0.1\n')
        f.write('1 0.3 0.3 0.2 0.2\n')
        f.write('2 0.7 0.7 0.15 0.15\n')
        path = Path(f.name)
    try:
        lines = _remap_label_file(path, source_names, stats)
        assert len(lines) == 3
        assert lines[0].startswith('5 ')  # pen
        assert lines[1].startswith('4 ')  # book
        assert lines[2].startswith('7 ')  # phone
        assert stats.boxes_kept == 3
    finally:
        path.unlink(missing_ok=True)
