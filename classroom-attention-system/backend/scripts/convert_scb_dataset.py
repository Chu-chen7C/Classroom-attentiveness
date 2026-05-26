#!/usr/bin/env python3
"""
从 SCB / POCO / STBD 等原始目录一键转换为项目 8 类 YOLO 数据集。

自动检测常见布局:
  - YOLO split:  images/{train,val} + labels/{train,val}
  - YOLO flat:   images/ + labels/
  - Nested:      train/images + train/labels
  - Darknet:     obj.names + train.txt / obj_train_data.txt
  - data.yaml:   读取 names 与 path

用法:
  python scripts/convert_scb_dataset.py --scb-root D:/datasets/SCB-dataset
  python scripts/convert_scb_dataset.py --scb-root ./scb_raw --output datasets/classroom_behavior_detect

  # 多源合并
  python scripts/convert_scb_dataset.py \\
    --scb-root D:/SCB-dataset D:/POCO-dataset \\
    --output datasets/classroom_behavior_detect
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

from scb_mapping import (
    TARGET_CLASS_NAMES,
    load_names_file,
    load_names_from_data_yaml,
    map_source_class_id,
    map_source_class_name,
)

IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}


@dataclass
class ConvertStats:
    images_copied: int = 0
    labels_written: int = 0
    boxes_kept: int = 0
    boxes_dropped: int = 0
    source_class_hits: Counter = field(default_factory=Counter)
    target_class_hits: Counter = field(default_factory=Counter)
    unmapped_source_classes: Set[str] = field(default_factory=set)
    layout_detected: str = ''


def _find_names(scb_root: Path) -> Tuple[List[str], str]:
    """返回 (class_names, source_description)。"""
    candidates = [
        ('obj.names', scb_root / 'obj.names'),
        ('names.txt', scb_root / 'names.txt'),
        ('classes.txt', scb_root / 'classes.txt'),
        ('data.yaml', scb_root / 'data.yaml'),
        ('data.yaml', scb_root / 'dataset' / 'data.yaml'),
    ]
    for label, path in candidates:
        if not path.is_file():
            continue
        if path.suffix == '.yaml':
            names = load_names_from_data_yaml(path)
        else:
            names = load_names_file(path)
        if names:
            return names, label
    # 递归浅层搜索
    for pattern in ('obj.names', 'data.yaml', 'names.txt'):
        for path in scb_root.rglob(pattern):
            if path.parent.name in ('weights', 'runs', '.git'):
                continue
            if pattern == 'data.yaml':
                names = load_names_from_data_yaml(path)
            else:
                names = load_names_file(path)
            if names:
                return names, str(path.relative_to(scb_root))
    return [], 'unknown'


def _label_path_for_image(img: Path, labels_root: Path) -> Path:
    return labels_root / f'{img.stem}.txt'


def _collect_yolo_pairs(
    images_dir: Path,
    labels_dir: Path,
) -> List[Tuple[Path, Path]]:
    if not images_dir.is_dir():
        return []
    pairs: List[Tuple[Path, Path]] = []
    for img in sorted(images_dir.rglob('*') if images_dir.is_dir() else []):
        if not img.is_file() or img.suffix.lower() not in IMAGE_EXT:
            continue
        lbl = _label_path_for_image(img, labels_dir)
        if not lbl.is_file():
            # 尝试与 images 同级的 labels 子树
            rel = img.relative_to(images_dir)
            lbl = labels_dir / rel.parent / f'{img.stem}.txt'
        if lbl.is_file():
            pairs.append((img, lbl))
    return pairs


def _discover_pairs(scb_root: Path) -> Tuple[List[Tuple[Path, Path, str]], str]:
    """
    返回 [(image, label, split_hint), ...], layout_name。
    split_hint: 'train' | 'val' | ''
    """
    layouts: List[Tuple[str, List[Tuple[Path, Path, str]]]] = []

    # YOLO split
    for split in ('train', 'val'):
        pairs = _collect_yolo_pairs(
            scb_root / 'images' / split,
            scb_root / 'labels' / split,
        )
        if pairs:
            layouts.append((
                f'yolo_split/{split}',
                [(i, l, split) for i, l in pairs],
            ))

    # Nested train/val
    for split in ('train', 'val'):
        pairs = _collect_yolo_pairs(
            scb_root / split / 'images',
            scb_root / split / 'labels',
        )
        if pairs:
            layouts.append((
                f'nested/{split}',
                [(i, l, split) for i, l in pairs],
            ))

    # Flat
    flat = _collect_yolo_pairs(scb_root / 'images', scb_root / 'labels')
    if flat:
        layouts.append(('yolo_flat', [(i, l, '') for i, l in flat]))

    # Darknet obj_train_data
    obj_dir = scb_root / 'obj_train_data'
    if obj_dir.is_dir():
        pairs = _collect_yolo_pairs(obj_dir / 'images', obj_dir / 'labels')
        if not pairs:
            pairs = _collect_yolo_pairs(obj_dir, obj_dir)
        if pairs:
            layouts.append(('darknet/obj_train_data', [(i, l, '') for i, l in pairs]))

    # train.txt 列表
    for list_name in ('train.txt', 'val.txt', 'obj_train_data.txt'):
        list_path = scb_root / list_name
        if not list_path.is_file():
            list_path = scb_root / 'obj_train_data' / list_name
        if not list_path.is_file():
            continue
        split = 'val' if 'val' in list_name else 'train' if 'train' in list_name else ''
        pairs_from_list: List[Tuple[Path, Path, str]] = []
        for line in list_path.read_text(encoding='utf-8', errors='ignore').splitlines():
            raw = line.strip().split()[0] if line.strip() else ''
            if not raw:
                continue
            img = Path(raw)
            if not img.is_absolute():
                img = (scb_root / raw).resolve()
            if not img.is_file():
                img = (scb_root / 'obj_train_data' / raw).resolve()
            if not img.is_file() or img.suffix.lower() not in IMAGE_EXT:
                continue
            lbl = img.with_suffix('.txt')
            if not lbl.is_file():
                lbl = scb_root / 'labels' / f'{img.stem}.txt'
            if lbl.is_file():
                pairs_from_list.append((img, lbl, split))
        if pairs_from_list:
            layouts.append((f'list/{list_name}', pairs_from_list))

    if not layouts:
        return [], 'none'

    # 选样本最多的一种布局组合（合并 train+val split）
    merged: Dict[Tuple[str, str], Tuple[Path, Path, str]] = {}
    layout_parts = []
    for layout_name, pairs in layouts:
        layout_parts.append(layout_name)
        for img, lbl, split in pairs:
            key = (str(img.resolve()), str(lbl.resolve()))
            merged[key] = (img, lbl, split or merged.get(key, ('', '', ''))[2])

    all_pairs = list(merged.values())
    layout_label = '+'.join(sorted(set(layout_parts)))
    return all_pairs, layout_label


def _remap_label_file(
    label_path: Path,
    source_names: List[str],
    stats: ConvertStats,
) -> List[str]:
    out_lines: List[str] = []
    text = label_path.read_text(encoding='utf-8', errors='ignore').strip()
    if not text:
        return out_lines
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) < 5:
            continue
        try:
            src_id = int(float(parts[0]))
        except ValueError:
            continue
        tgt_id = map_source_class_id(src_id, source_names)
        if tgt_id is None:
            stats.boxes_dropped += 1
            if 0 <= src_id < len(source_names):
                stats.unmapped_source_classes.add(source_names[src_id])
            continue
        stats.boxes_kept += 1
        if 0 <= src_id < len(source_names):
            stats.source_class_hits[source_names[src_id]] += 1
        stats.target_class_hits[TARGET_CLASS_NAMES[tgt_id]] += 1
        out_lines.append(f'{tgt_id} {" ".join(parts[1:5])}')
    return out_lines


def _write_data_yaml(output_root: Path) -> Path:
    names_block = '\n'.join(f'  {i}: {n}' for i, n in enumerate(TARGET_CLASS_NAMES))
    content = f"""# 由 convert_scb_dataset.py 生成
path: {output_root.as_posix()}
train: images/train
val: images/val

names:
{names_block}
"""
    yaml_path = output_root / 'data.yaml'
    yaml_path.write_text(content, encoding='utf-8')
    return yaml_path


def _unique_dest_name(stem: str, used: Set[str]) -> str:
    if stem not in used:
        used.add(stem)
        return stem
    i = 1
    while f'{stem}_{i}' in used:
        i += 1
    name = f'{stem}_{i}'
    used.add(name)
    return name


def convert_root(
    scb_root: Path,
    out_train_img: Path,
    out_train_lbl: Path,
    out_val_img: Path,
    out_val_lbl: Path,
    val_ratio: float,
    seed: int,
    skip_empty: bool,
    used_stems: Set[str],
) -> ConvertStats:
    stats = ConvertStats()
    source_names, names_src = _find_names(scb_root)
    stats.layout_detected = names_src

    pairs, layout = _discover_pairs(scb_root)
    if layout != 'none':
        stats.layout_detected = f'{layout}; names={names_src}'

    if not pairs:
        print(f'  [跳过] {scb_root} — 未找到 image/label 对')
        return stats

    if not source_names:
        print(f'  [警告] {scb_root} — 未找到 obj.names/data.yaml，将尝试按 id 直接映射（需 id 已是 0-7）')
        source_names = list(TARGET_CLASS_NAMES)

    # 按 split_hint 分组；无 hint 的稍后随机划分
    train_items: List[Tuple[Path, Path]] = []
    val_items: List[Tuple[Path, Path]] = []
    unassigned: List[Tuple[Path, Path]] = []

    for img, lbl, split in pairs:
        if split == 'train':
            train_items.append((img, lbl))
        elif split == 'val':
            val_items.append((img, lbl))
        else:
            unassigned.append((img, lbl))

    if unassigned:
        rng = random.Random(seed)
        rng.shuffle(unassigned)
        val_n = max(0, int(len(unassigned) * val_ratio))
        val_items.extend(unassigned[:val_n])
        train_items.extend(unassigned[val_n:])

    def _emit(split_pairs: List[Tuple[Path, Path]], img_dir: Path, lbl_dir: Path) -> None:
        img_dir.mkdir(parents=True, exist_ok=True)
        lbl_dir.mkdir(parents=True, exist_ok=True)
        for img, lbl in split_pairs:
            remapped = _remap_label_file(lbl, source_names, stats)
            if skip_empty and not remapped:
                continue
            stem = _unique_dest_name(img.stem, used_stems)
            ext = img.suffix.lower() or '.jpg'
            dst_img = img_dir / f'{stem}{ext}'
            dst_lbl = lbl_dir / f'{stem}.txt'
            if not dst_img.exists():
                shutil.copy2(img, dst_img)
            dst_lbl.write_text('\n'.join(remapped) + ('\n' if remapped else ''), encoding='utf-8')
            stats.images_copied += 1
            stats.labels_written += 1

    _emit(train_items, out_train_img, out_train_lbl)
    _emit(val_items, out_val_img, out_val_lbl)
    print(
        f'  {scb_root.name}: layout={layout}, names={names_src}, '
        f'pairs={len(pairs)}, kept_boxes={stats.boxes_kept}'
    )
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description='SCB 原始目录 → 8 类 YOLO 数据集')
    parser.add_argument(
        '--scb-root',
        nargs='+',
        required=True,
        help='SCB/POCO 等原始数据根目录（可多个）',
    )
    parser.add_argument('--output', default='datasets/classroom_behavior_detect')
    parser.add_argument('--val-ratio', type=float, default=0.2)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument(
        '--skip-empty',
        action='store_true',
        default=True,
        help='跳过映射后无框的图片（默认开启）',
    )
    parser.add_argument(
        '--keep-empty',
        action='store_true',
        help='保留无框图片（覆盖 --skip-empty）',
    )
    parser.add_argument(
        '--clean',
        action='store_true',
        help='转换前清空 output/images 与 output/labels',
    )
    args = parser.parse_args()

    skip_empty = not args.keep_empty and args.skip_empty
    out = Path(args.output).resolve()
    train_img = out / 'images' / 'train'
    train_lbl = out / 'labels' / 'train'
    val_img = out / 'images' / 'val'
    val_lbl = out / 'labels' / 'val'

    if args.clean and out.exists():
        for sub in (train_img, train_lbl, val_img, val_lbl):
            if sub.is_dir():
                shutil.rmtree(sub)

    total = ConvertStats()
    used_stems: Set[str] = set()

    for root_str in args.scb_root:
        root = Path(root_str).resolve()
        if not root.is_dir():
            print(f'[错误] 目录不存在: {root}')
            continue
        st = convert_root(
            root,
            train_img,
            train_lbl,
            val_img,
            val_lbl,
            args.val_ratio,
            args.seed,
            skip_empty,
            used_stems,
        )
        total.images_copied += st.images_copied
        total.labels_written += st.labels_written
        total.boxes_kept += st.boxes_kept
        total.boxes_dropped += st.boxes_dropped
        total.source_class_hits.update(st.source_class_hits)
        total.target_class_hits.update(st.target_class_hits)
        total.unmapped_source_classes.update(st.unmapped_source_classes)

    yaml_path = _write_data_yaml(out)

    report = {
        'output': str(out),
        'data_yaml': str(yaml_path),
        'images': total.images_copied,
        'labels': total.labels_written,
        'boxes_kept': total.boxes_kept,
        'boxes_dropped': total.boxes_dropped,
        'source_class_hits': dict(total.source_class_hits),
        'target_class_hits': dict(total.target_class_hits),
        'unmapped_source_classes': sorted(total.unmapped_source_classes),
        'target_classes': list(TARGET_CLASS_NAMES),
    }
    report_path = out / 'scb_convert_report.json'
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    print('\n转换完成')
    print(f'  输出目录: {out}')
    print(f'  图片: {total.images_copied}  保留框: {total.boxes_kept}  丢弃框: {total.boxes_dropped}')
    print(f'  目标类分布: {dict(total.target_class_hits)}')
    if total.unmapped_source_classes:
        print(f'  未映射源类: {sorted(total.unmapped_source_classes)}')
    print(f'  data.yaml: {yaml_path}')
    print(f'  报告: {report_path}')
    print('\n下一步:')
    print('  python scripts/train_classroom_behavior_detector.py --data', yaml_path)
    print('  # 或 pen/book 迁移学习:')
    print('  python scripts/build_pen_book_transfer_dataset.py --source', out)
    print('  python scripts/train_behavior_transfer_pen_book.py')


if __name__ == '__main__':
    main()
