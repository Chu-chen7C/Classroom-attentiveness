#!/usr/bin/env python3
"""
将 YOLO 格式标注整理为统一课堂行为检测数据集，并生成 data.yaml。

输入目录结构（每个 split）:
  <root>/images/train/*.jpg
  <root>/labels/train/*.txt   # class x_center y_center w h (normalized)

或按类别子目录（自动转 YOLO，需已有 labels 则跳过）:
  <import_root>/<class_slug>/images/*.jpg + 同名 .txt

用法:
  python scripts/prepare_behavior_yolo_dataset.py \\
    --import-dirs datasets/poco_raw datasets/scb_raw \\
    --output datasets/classroom_behavior_detect
"""
from __future__ import annotations

import argparse
import random
import shutil
from pathlib import Path
from typing import Dict, List, Tuple

DEFAULT_NAMES = [
    'raise_head',
    'bow_head',
    'turn_head',
    'raise_hand',
    'book',
    'pen',
    'sleep',
    'phone',
]

IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}


def _collect_pairs(images_dir: Path, labels_dir: Path) -> List[Tuple[Path, Path]]:
    pairs = []
    if not images_dir.is_dir():
        return pairs
    for img in sorted(images_dir.iterdir()):
        if not img.is_file() or img.suffix.lower() not in IMAGE_EXT:
            continue
        lbl = labels_dir / f'{img.stem}.txt'
        if lbl.is_file():
            pairs.append((img, lbl))
    return pairs


def _copy_split(pairs: List[Tuple[Path, Path]], out_images: Path, out_labels: Path) -> int:
    out_images.mkdir(parents=True, exist_ok=True)
    out_labels.mkdir(parents=True, exist_ok=True)
    n = 0
    for img, lbl in pairs:
        dst_img = out_images / img.name
        dst_lbl = out_labels / lbl.name
        if not dst_img.exists():
            shutil.copy2(img, dst_img)
        if not dst_lbl.exists():
            shutil.copy2(lbl, dst_lbl)
        n += 1
    return n


def write_data_yaml(output_root: Path, names: List[str]) -> Path:
    yaml_path = output_root / 'data.yaml'
    names_block = '\n'.join(f'  {i}: {n}' for i, n in enumerate(names))
    content = f"""# Classroom behavior detection — Phase B
path: {output_root.as_posix()}
train: images/train
val: images/val

names:
{names_block}
"""
    yaml_path.write_text(content, encoding='utf-8')
    return yaml_path


def main() -> None:
    parser = argparse.ArgumentParser(description='准备课堂行为 YOLO 检测数据集')
    parser.add_argument(
        '--import-dirs',
        nargs='*',
        default=[],
        help='已有 YOLO 结构的数据根目录（含 images/train, labels/train）',
    )
    parser.add_argument('--output', default='datasets/classroom_behavior_detect')
    parser.add_argument('--val-ratio', type=float, default=0.2)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--class-names', nargs='*', default=DEFAULT_NAMES)
    args = parser.parse_args()

    out = Path(args.output).resolve()
    train_img = out / 'images' / 'train'
    train_lbl = out / 'labels' / 'train'
    val_img = out / 'images' / 'val'
    val_lbl = out / 'labels' / 'val'

    all_pairs: List[Tuple[Path, Path]] = []
    for root_str in args.import_dirs:
        root = Path(root_str).resolve()
        for split in ('train', 'val', ''):
            if split:
                img_d = root / 'images' / split
                lbl_d = root / 'labels' / split
            else:
                img_d = root / 'images'
                lbl_d = root / 'labels'
            all_pairs.extend(_collect_pairs(img_d, lbl_d))

    if not all_pairs:
        print('未找到任何 image/label 对，将仅生成空 data.yaml 模板。')
        write_data_yaml(out, list(args.class_names))
        print(f'模板: {out / "data.yaml"}')
        return

    rng = random.Random(args.seed)
    rng.shuffle(all_pairs)
    val_n = max(1, int(len(all_pairs) * args.val_ratio))
    val_pairs = all_pairs[:val_n]
    train_pairs = all_pairs[val_n:]

    nt = _copy_split(train_pairs, train_img, train_lbl)
    nv = _copy_split(val_pairs, val_img, val_lbl)
    yaml_path = write_data_yaml(out, list(args.class_names))

    print(f'输出: {out}')
    print(f'  train: {nt}  val: {nv}')
    print(f'  data.yaml: {yaml_path}')


if __name__ == '__main__':
    main()
