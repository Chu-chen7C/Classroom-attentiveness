#!/usr/bin/env python3
"""
从已转换的 8 类数据集中抽取 pen/book 子集，用于 COCO 预训练迁移学习。

只保留含 book(4) / pen(5) 的标注，并重映射为 2 类:
  0: book
  1: pen

用法:
  python scripts/build_pen_book_transfer_dataset.py \\
    --source datasets/classroom_behavior_detect \\
    --output datasets/classroom_behavior_pen_book
"""
from __future__ import annotations

import argparse
import json
import shutil
from collections import Counter
from pathlib import Path
from typing import List, Tuple

# 8 类数据集中 book=4, pen=5
SRC_BOOK = 4
SRC_PEN = 5
PEN_BOOK_NAMES = ('book', 'pen')
REMAP = {SRC_BOOK: 0, SRC_PEN: 1}

IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}


def _filter_label_lines(text: str) -> Tuple[List[str], Counter]:
    hits = Counter()
    out: List[str] = []
    for line in text.strip().splitlines():
        parts = line.strip().split()
        if len(parts) < 5:
            continue
        try:
            cid = int(float(parts[0]))
        except ValueError:
            continue
        if cid not in REMAP:
            continue
        new_id = REMAP[cid]
        out.append(f'{new_id} {" ".join(parts[1:5])}')
        hits[PEN_BOOK_NAMES[new_id]] += 1
    return out, hits


def _process_split(
    src_img: Path,
    src_lbl: Path,
    dst_img: Path,
    dst_lbl: Path,
    min_boxes: int,
) -> Tuple[int, Counter]:
    dst_img.mkdir(parents=True, exist_ok=True)
    dst_lbl.mkdir(parents=True, exist_ok=True)
    total_hits = Counter()
    n = 0
    if not src_img.is_dir():
        return 0, total_hits
    for img in sorted(src_img.iterdir()):
        if not img.is_file() or img.suffix.lower() not in IMAGE_EXT:
            continue
        lbl = src_lbl / f'{img.stem}.txt'
        if not lbl.is_file():
            continue
        lines, hits = _filter_label_lines(lbl.read_text(encoding='utf-8', errors='ignore'))
        if len(lines) < min_boxes:
            continue
        shutil.copy2(img, dst_img / img.name)
        (dst_lbl / lbl.name).write_text('\n'.join(lines) + '\n', encoding='utf-8')
        total_hits.update(hits)
        n += 1
    return n, total_hits


def write_data_yaml(output_root: Path) -> Path:
    yaml_path = output_root / 'data_pen_book.yaml'
    content = f"""# pen/book 迁移学习子集 — build_pen_book_transfer_dataset.py
path: {output_root.as_posix()}
train: images/train
val: images/val

names:
  0: book
  1: pen
"""
    yaml_path.write_text(content, encoding='utf-8')
    return yaml_path


def main() -> None:
    parser = argparse.ArgumentParser(description='构建 pen/book 2 类迁移子集')
    parser.add_argument('--source', default='datasets/classroom_behavior_detect')
    parser.add_argument('--output', default='datasets/classroom_behavior_pen_book')
    parser.add_argument(
        '--min-boxes',
        type=int,
        default=1,
        help='每张图至少保留几个 pen/book 框',
    )
    parser.add_argument('--clean', action='store_true', help='清空输出目录')
    args = parser.parse_args()

    src = Path(args.source).resolve()
    out = Path(args.output).resolve()

    if args.clean and out.exists():
        shutil.rmtree(out)

    nt, ht = _process_split(
        src / 'images' / 'train',
        src / 'labels' / 'train',
        out / 'images' / 'train',
        out / 'labels' / 'train',
        args.min_boxes,
    )
    nv, hv = _process_split(
        src / 'images' / 'val',
        src / 'labels' / 'val',
        out / 'images' / 'val',
        out / 'labels' / 'val',
        args.min_boxes,
    )

    yaml_path = write_data_yaml(out)
    hits = ht + hv
    report = {
        'source': str(src),
        'output': str(out),
        'train_images': nt,
        'val_images': nv,
        'class_hits': dict(hits),
    }
    (out / 'pen_book_subset_report.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding='utf-8',
    )

    print(f'pen/book 子集: {out}')
    print(f'  train: {nt}  val: {nv}')
    print(f'  框分布: {dict(hits)}')
    print(f'  data: {yaml_path}')
    print('\n迁移训练:')
    print('  python scripts/train_behavior_transfer_pen_book.py \\')
    print(f'    --pen-book-data {yaml_path}')


if __name__ == '__main__':
    main()
