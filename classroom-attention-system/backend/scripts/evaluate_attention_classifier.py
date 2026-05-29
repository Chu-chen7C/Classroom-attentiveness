#!/usr/bin/env python3
"""
离线评估专注四分类模型（验证集准确率 / 混淆矩阵）。

用法:
  python scripts/evaluate_attention_classifier.py \\
    --model runs/classify/runs/attention_cls/exp/weights/best.pt \\
    --data datasets/attention_cls/val
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
from ultralytics import YOLO

IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.bmp'}


def collect_by_class(val_root: Path) -> Dict[str, List[Path]]:
    out: Dict[str, List[Path]] = {}
    for class_dir in sorted(val_root.iterdir()):
        if not class_dir.is_dir():
            continue
        imgs = sorted(
            p for p in class_dir.iterdir()
            if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
        )
        if imgs:
            out[class_dir.name] = imgs
    return out


def evaluate(model_path: Path, val_root: Path) -> Tuple[dict, float]:
    model = YOLO(str(model_path))
    by_class = collect_by_class(val_root)
    if not by_class:
        raise ValueError(f'验证集为空: {val_root}')

    names = model.names or {}
    idx_to_name = {int(k): v for k, v in names.items()} if names else {}
    if not idx_to_name:
        idx_to_name = {i: n for i, n in enumerate(sorted(by_class.keys()))}

    confusion: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    total = 0
    correct = 0

    for true_label, paths in by_class.items():
        for img_path in paths:
            img = cv2.imread(str(img_path))
            if img is None:
                continue
            results = model.predict(img, verbose=False)
            if not results:
                continue
            r0 = results[0]
            if not hasattr(r0, 'probs') or r0.probs is None:
                continue
            pred_idx = int(r0.probs.top1)
            pred_label = idx_to_name.get(pred_idx, str(pred_idx))
            confusion[true_label][pred_label] += 1
            total += 1
            if pred_label == true_label:
                correct += 1

    accuracy = (correct / total) if total else 0.0
    report = {
        'model': str(model_path),
        'val_root': str(val_root),
        'total': total,
        'correct': correct,
        'accuracy': round(accuracy, 4),
        'confusion': {k: dict(v) for k, v in confusion.items()},
        'class_names': idx_to_name,
    }
    return report, accuracy


def main() -> None:
    parser = argparse.ArgumentParser(description='评估专注四分类模型')
    parser.add_argument('--model', required=True, help='best.pt 路径')
    parser.add_argument('--data', default='datasets/attention_cls/val', help='验证集根目录')
    parser.add_argument('--output', default='', help='可选 JSON 报告路径')
    args = parser.parse_args()

    model_path = Path(args.model).resolve()
    val_root = Path(args.data).resolve()
    if not model_path.is_file():
        raise FileNotFoundError(f'模型不存在: {model_path}')
    if not val_root.is_dir():
        raise FileNotFoundError(f'验证集不存在: {val_root}')

    report, accuracy = evaluate(model_path, val_root)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print(f'\nTop-1 准确率: {accuracy * 100:.2f}% ({report["correct"]}/{report["total"]})')

    if args.output:
        out_path = Path(args.output).resolve()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'报告已写入: {out_path}')


if __name__ == '__main__':
    main()
