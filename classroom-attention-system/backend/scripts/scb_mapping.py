"""
SCB / POCO / STBD 等课堂行为数据集 → 本项目 8 类统一 slug 映射。

目标类（与 classroom_behavior_detect/data.yaml 一致）:
  raise_head, bow_head, turn_head, raise_hand, book, pen, sleep, phone
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

TARGET_CLASS_NAMES: Tuple[str, ...] = (
    'raise_head',
    'bow_head',
    'turn_head',
    'raise_hand',
    'book',
    'pen',
    'sleep',
    'phone',
)

TARGET_INDEX: Dict[str, int] = {n: i for i, n in enumerate(TARGET_CLASS_NAMES)}


def _norm(name: str) -> str:
    s = str(name or '').strip().lower()
    s = s.replace('–', '-').replace('—', '-')
    s = re.sub(r'[\s_\-]+', ' ', s)
    return s.strip()


# SCB-Dataset5 / SCB3 / STBD-08 / POCO 常见别名 → 目标 slug
SCB_ALIAS_TO_TARGET: Dict[str, str] = {
    # 抬头
    'raise head': 'raise_head',
    'raisehead': 'raise_head',
    'raise_head': 'raise_head',
    'looking up': 'raise_head',
    'lookup': 'raise_head',
    'listen': 'raise_head',
    'listening': 'raise_head',
    # 低头
    'bow head': 'bow_head',
    'bowhead': 'bow_head',
    'bow_head': 'bow_head',
    'low head': 'bow_head',
    'head down': 'bow_head',
    'head_down': 'bow_head',
    'bowing head': 'bow_head',
    'bend': 'bow_head',
    # 转头 / 聊天
    'turn head': 'turn_head',
    'turnhead': 'turn_head',
    'turn_head': 'turn_head',
    'turning around': 'turn_head',
    'turning head': 'turn_head',
    'talk': 'turn_head',
    'discuss': 'turn_head',
    'discussing': 'turn_head',
    'chat': 'turn_head',
    # 举手
    'hand raising': 'raise_hand',
    'hand-raising': 'raise_hand',
    'hand_raising': 'raise_hand',
    'raise hand': 'raise_hand',
    'raise_hand': 'raise_hand',
    'raising hand': 'raise_hand',
    'handraising': 'raise_hand',
    'answer': 'raise_hand',
    # 书 / 阅读
    'book': 'book',
    'read': 'book',
    'reading': 'book',
    'look book': 'book',
    'look_book': 'book',
    'lookbook': 'book',
    'notebook': 'book',
    # 笔 / 写字（SCB write 框常覆盖手部+笔，映射为 pen）
    'pen': 'pen',
    'write': 'pen',
    'writing': 'pen',
    'pencil': 'pen',
    # 睡觉 / 趴桌
    'sleep': 'sleep',
    'sleeping': 'sleep',
    'sleeping on the desk': 'sleep',
    'leaning on the desk': 'sleep',
    'leaning over the table': 'sleep',
    'lean on desk': 'sleep',
    'yawn': 'sleep',
    'groveling': 'sleep',
    'grovelling': 'sleep',
    # 手机
    'phone': 'phone',
    'mobile': 'phone',
    'using the phone': 'phone',
    'using phone': 'phone',
    'play phone': 'phone',
    'play_phone': 'phone',
    'using mobile phone': 'phone',
}


def map_source_class_name(name: str) -> Optional[str]:
    """将源数据集类名映射到目标 slug；无法映射返回 None。"""
    key = _norm(name)
    if not key:
        return None
    if key in SCB_ALIAS_TO_TARGET:
        return SCB_ALIAS_TO_TARGET[key]
    compact = key.replace(' ', '')
    if compact in SCB_ALIAS_TO_TARGET:
        return SCB_ALIAS_TO_TARGET[compact]
    underscored = key.replace(' ', '_')
    if underscored in SCB_ALIAS_TO_TARGET:
        return SCB_ALIAS_TO_TARGET[underscored]
    return None


def map_source_class_id(
    class_id: int,
    source_names: List[str],
) -> Optional[int]:
    if class_id < 0 or class_id >= len(source_names):
        return None
    slug = map_source_class_name(source_names[class_id])
    if slug is None:
        return None
    return TARGET_INDEX.get(slug)


def load_names_file(path) -> List[str]:
    from pathlib import Path
    p = Path(path)
    if not p.is_file():
        return []
    lines = []
    for line in p.read_text(encoding='utf-8', errors='ignore').splitlines():
        t = line.strip()
        if t and not t.startswith('#'):
            lines.append(t)
    return lines


def load_names_from_data_yaml(path) -> List[str]:
    from pathlib import Path
    p = Path(path)
    if not p.is_file():
        return []
    try:
        import yaml
        data = yaml.safe_load(p.read_text(encoding='utf-8'))
    except Exception:
        return []
    if not isinstance(data, dict):
        return []
    names = data.get('names')
    if isinstance(names, dict):
        return [str(names[k]) for k in sorted(names.keys(), key=lambda x: int(x))]
    if isinstance(names, list):
        return [str(x) for x in names]
    return []
