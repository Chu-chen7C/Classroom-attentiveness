#!/usr/bin/env python3
"""
训练课堂行为 YOLO 检测模型（阶段 B）。

前置（二选一）:
  python scripts/convert_scb_dataset.py --scb-root /path/to/SCB-dataset
  python scripts/prepare_behavior_yolo_dataset.py --import-dirs ...

示例:
  python scripts/train_classroom_behavior_detector.py \\
    --data datasets/classroom_behavior_detect/data.yaml \\
    --epochs 120 --imgsz 960 --batch 8 --name classroom_behavior_v1
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ultralytics import YOLO

from app.paths import backend_dir


def main() -> None:
    parser = argparse.ArgumentParser(description='训练课堂行为 YOLO 检测器')
    parser.add_argument(
        '--data',
        default='datasets/classroom_behavior_detect/data.yaml',
        help='data.yaml 路径',
    )
    parser.add_argument('--base-model', default='yolo11n.pt', help='预训练权重（推荐 YOLO11n）')
    parser.add_argument('--epochs', type=int, default=120)
    parser.add_argument('--imgsz', type=int, default=960, help='小目标建议 960–1280')
    parser.add_argument('--batch', type=int, default=8)
    parser.add_argument('--patience', type=int, default=25)
    parser.add_argument('--workers', type=int, default=4)
    # Ultralytics 检测任务会自动加 runs/detect/ 前缀，此处勿写 runs/detect/ 以免路径重复嵌套
    parser.add_argument('--project', default='classroom_behavior')
    parser.add_argument('--name', default='exp')
    parser.add_argument('--device', default='', help='cuda device id 或 cpu')
    args = parser.parse_args()

    data_path = Path(args.data).resolve()
    if not data_path.is_file():
        raise FileNotFoundError(
            f'未找到 {data_path}，请先运行 prepare_behavior_yolo_dataset.py'
        )

    model = YOLO(args.base_model)
    train_kw = dict(
        data=str(data_path),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        patience=args.patience,
        workers=args.workers,
        project=args.project,
        name=args.name,
        exist_ok=True,
        # 小目标：略提高 mosaic，关闭过大 scale 抖动可按需调
        mosaic=1.0,
        mixup=0.1,
    )
    if args.device:
        train_kw['device'] = args.device

    results = model.train(**train_kw)

    run_dir = Path(backend_dir()) / 'runs' / 'detect' / args.project / args.name
    best = run_dir / 'weights' / 'best.pt'
    meta = {
        'data': str(data_path),
        'best_pt': str(best) if best.is_file() else None,
        'epochs': args.epochs,
        'imgsz': args.imgsz,
    }
    with (run_dir / 'train_meta.json').open('w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print('\n训练完成。')
    print(f'  最佳权重: {best}')
    print('  在 .env 中设置:')
    print(f'  BEHAVIOR_DET_ENABLED=true')
    print(f'  BEHAVIOR_DET_MODEL_PATH={best}')


if __name__ == '__main__':
    main()
