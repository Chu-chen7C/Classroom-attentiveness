#!/usr/bin/env python3
"""
COCO 预训练 YOLO11n → pen/book 小目标迁移 → 全 8 类微调。

推荐流程:
  1. python scripts/convert_scb_dataset.py --scb-root /path/to/SCB-dataset
  2. python scripts/build_pen_book_transfer_dataset.py --source datasets/classroom_behavior_detect
  3. python scripts/train_behavior_transfer_pen_book.py

两阶段说明:
  Stage 1: yolo11n.pt (COCO) + pen/book 2 类，freeze 前 10 层，imgsz=1280
  Stage 2: Stage1 best.pt + 全 8 类 data.yaml，解冻全网微调

仅训练 pen/book（跳过后续 8 类）:
  python scripts/train_behavior_transfer_pen_book.py --stage1-only

示例:
  python scripts/train_behavior_transfer_pen_book.py \\
    --pen-book-data datasets/classroom_behavior_pen_book/data_pen_book.yaml \\
    --full-data datasets/classroom_behavior_detect/data.yaml \\
    --stage1-epochs 50 --stage2-epochs 80
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ultralytics import YOLO

DEFAULT_PEN_BOOK = 'datasets/classroom_behavior_pen_book/data_pen_book.yaml'
DEFAULT_FULL = 'datasets/classroom_behavior_detect/data.yaml'
DEFAULT_COCO = 'yolo11n.pt'


def _train_stage(
    base_model: str,
    data_yaml: Path,
    *,
    epochs: int,
    imgsz: int,
    batch: int,
    freeze: int,
    project: str,
    name: str,
    device: str,
    patience: int,
    workers: int,
) -> Path:
    model = YOLO(base_model)
    kw = dict(
        data=str(data_yaml),
        epochs=epochs,
        imgsz=imgsz,
        batch=batch,
        patience=patience,
        workers=workers,
        project=project,
        name=name,
        exist_ok=True,
        mosaic=1.0,
        mixup=0.15 if freeze > 0 else 0.1,
    )
    if freeze > 0:
        kw['freeze'] = freeze
    if device:
        kw['device'] = device
    model.train(**kw)
    best = Path(project) / name / 'weights' / 'best.pt'
    if not best.is_file():
        raise FileNotFoundError(f'未找到 Stage 权重: {best}')
    return best


def main() -> None:
    parser = argparse.ArgumentParser(description='pen/book COCO 迁移 + 8 类微调')
    parser.add_argument('--pen-book-data', default=DEFAULT_PEN_BOOK)
    parser.add_argument('--full-data', default=DEFAULT_FULL)
    parser.add_argument('--coco-model', default=DEFAULT_COCO, help='COCO 预训练权重')
    parser.add_argument('--stage1-epochs', type=int, default=50)
    parser.add_argument('--stage2-epochs', type=int, default=80)
    parser.add_argument('--stage1-imgsz', type=int, default=1280, help='pen/book 小目标用大分辨率')
    parser.add_argument('--stage2-imgsz', type=int, default=960)
    parser.add_argument('--batch', type=int, default=8)
    parser.add_argument('--freeze', type=int, default=10, help='Stage1 冻结前 N 层')
    parser.add_argument('--patience', type=int, default=20)
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--project', default='runs/detect/classroom_behavior_transfer')
    parser.add_argument('--stage1-name', default='stage1_pen_book')
    parser.add_argument('--stage2-name', default='stage2_full8')
    parser.add_argument('--device', default='')
    parser.add_argument('--stage1-only', action='store_true', help='只跑 Stage1 pen/book')
    parser.add_argument('--skip-stage1', action='store_true', help='跳过 Stage1，直接从 COCO 训 8 类')
    parser.add_argument('--stage1-weights', default='', help='已有 Stage1 best.pt，跳过 Stage1 训练')
    args = parser.parse_args()

    pen_book_yaml = Path(args.pen_book_data).resolve()
    full_yaml = Path(args.full_data).resolve()

    meta = {
        'coco_model': args.coco_model,
        'pen_book_data': str(pen_book_yaml),
        'full_data': str(full_yaml),
        'stages': {},
    }

    stage1_best: Path | None = None

    if args.stage1_weights:
        stage1_best = Path(args.stage1_weights).resolve()
        if not stage1_best.is_file():
            raise FileNotFoundError(stage1_best)
        meta['stages']['stage1'] = {'skipped': True, 'weights': str(stage1_best)}
        print(f'使用已有 Stage1 权重: {stage1_best}')
    elif not args.skip_stage1:
        if not pen_book_yaml.is_file():
            raise FileNotFoundError(
                f'未找到 {pen_book_yaml}，请先运行 build_pen_book_transfer_dataset.py'
            )
        print('=== Stage 1: COCO → pen/book (freeze backbone) ===')
        stage1_best = _train_stage(
            args.coco_model,
            pen_book_yaml,
            epochs=args.stage1_epochs,
            imgsz=args.stage1_imgsz,
            batch=args.batch,
            freeze=args.freeze,
            project=args.project,
            name=args.stage1_name,
            device=args.device,
            patience=args.patience,
            workers=args.workers,
        )
        meta['stages']['stage1'] = {
            'epochs': args.stage1_epochs,
            'imgsz': args.stage1_imgsz,
            'freeze': args.freeze,
            'best_pt': str(stage1_best),
        }
        print(f'Stage1 完成: {stage1_best}')

    if args.stage1_only:
        run_dir = Path(args.project) / args.stage1_name
        _write_meta(run_dir, meta)
        print('\nStage1-only 完成。可设置 BEHAVIOR_DET_MODEL_PATH 仅用于 pen/book 检测（2 类需改服务映射）。')
        print('建议继续 Stage2 得到完整 8 类模型。')
        return

    if not full_yaml.is_file():
        raise FileNotFoundError(
            f'未找到 {full_yaml}，请先运行 convert_scb_dataset.py'
        )

    base_for_stage2 = str(stage1_best) if stage1_best else args.coco_model
    print(f'=== Stage 2: {base_for_stage2} → 8 类全量微调 ===')
    stage2_best = _train_stage(
        base_for_stage2,
        full_yaml,
        epochs=args.stage2_epochs,
        imgsz=args.stage2_imgsz,
        batch=args.batch,
        freeze=0,
        project=args.project,
        name=args.stage2_name,
        device=args.device,
        patience=args.patience,
        workers=args.workers,
    )
    meta['stages']['stage2'] = {
        'epochs': args.stage2_epochs,
        'imgsz': args.stage2_imgsz,
        'base': base_for_stage2,
        'best_pt': str(stage2_best),
    }

    run_dir = Path(args.project) / args.stage2_name
    _write_meta(run_dir, meta)

    print('\n迁移训练完成。')
    print(f'  推荐部署权重: {stage2_best}')
    print('  .env:')
    print('  BEHAVIOR_DET_ENABLED=true')
    print(f'  BEHAVIOR_DET_MODEL_PATH={stage2_best}')


def _write_meta(run_dir: Path, meta: dict) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    with (run_dir / 'transfer_meta.json').open('w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


if __name__ == '__main__':
    main()
