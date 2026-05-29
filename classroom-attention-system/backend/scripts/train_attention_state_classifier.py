import argparse
import json
import random
import shutil
from pathlib import Path
from typing import Dict, List, Tuple

from ultralytics import YOLO

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def collect_images(directory: Path) -> List[Path]:
    return sorted(
        p for p in directory.rglob("*")
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )


def prepare_dataset(
    source_dirs: Dict[str, Path],
    output_root: Path,
    val_ratio: float,
    seed: int,
) -> Tuple[Path, Dict[str, Dict[str, int]]]:
    random.seed(seed)
    dataset_root = output_root / "attention_cls"

    if dataset_root.exists():
        shutil.rmtree(dataset_root)

    stats: Dict[str, Dict[str, int]] = {}

    for class_name, class_dir in source_dirs.items():
        images = collect_images(class_dir)
        if not images:
            raise ValueError(f"类别目录为空，无法训练: {class_name} -> {class_dir}")

        random.shuffle(images)
        val_count = max(1, int(len(images) * val_ratio))
        val_images = images[:val_count]
        train_images = images[val_count:]

        # 极小数据集兜底：至少保证 train/val 各有 1 张
        if not train_images:
            train_images, val_images = val_images[:1], val_images[1:]
        if not val_images:
            val_images = train_images[:1]

        train_class_dir = dataset_root / "train" / class_name
        val_class_dir = dataset_root / "val" / class_name
        train_class_dir.mkdir(parents=True, exist_ok=True)
        val_class_dir.mkdir(parents=True, exist_ok=True)

        for img in train_images:
            shutil.copy2(img, train_class_dir / img.name)
        for img in val_images:
            shutil.copy2(img, val_class_dir / img.name)

        stats[class_name] = {
            "total": len(images),
            "train": len(train_images),
            "val": len(val_images),
        }

    return dataset_root, stats


def oversample_train_set(dataset_root: Path, seed: int) -> Dict[str, int]:
    rng = random.Random(seed)
    train_root = dataset_root / "train"
    class_dirs = [d for d in train_root.iterdir() if d.is_dir()]
    counts = {d.name: len(collect_images(d)) for d in class_dirs}
    target = max(counts.values()) if counts else 0
    added = {d.name: 0 for d in class_dirs}

    for d in class_dirs:
        images = collect_images(d)
        if not images:
            continue
        need = target - len(images)
        for i in range(need):
            src = rng.choice(images)
            new_name = f"{src.stem}__dup{i}{src.suffix}"
            dst = d / new_name
            shutil.copy2(src, dst)
            added[d.name] += 1
    return added


def main() -> None:
    parser = argparse.ArgumentParser(description="训练课堂行为状态分类模型")
    parser.add_argument("--head-down", required=True, help="低头不看黑板图片目录")
    parser.add_argument("--attentive", required=True, help="认真听课图片目录")
    parser.add_argument("--chatting", required=True, help="左右聊天图片目录")
    parser.add_argument("--other", required=True, help="其他行为图片目录")
    parser.add_argument("--epochs", type=int, default=60, help="训练轮数")
    parser.add_argument("--imgsz", type=int, default=384, help="输入尺寸（默认 384，利于后排小目标/人体 ROI）")
    parser.add_argument("--batch", type=int, default=16, help="批大小")
    parser.add_argument("--patience", type=int, default=20, help="早停轮数")
    parser.add_argument("--workers", type=int, default=2, help="数据加载并行数")
    parser.add_argument("--val-ratio", type=float, default=0.2, help="验证集占比")
    parser.add_argument("--seed", type=int, default=42, help="随机种子")
    parser.add_argument(
        "--balance-train",
        action="store_true",
        help="对训练集少数类进行过采样到同一数量",
    )
    parser.add_argument(
        "--output-root",
        default="datasets",
        help="生成数据集根目录（会创建 attention_cls 子目录）",
    )
    parser.add_argument(
        "--project",
        default="runs/attention_cls",
        help="训练输出目录（Ultralytics project）",
    )
    parser.add_argument("--name", default="exp", help="本次训练名称")
    parser.add_argument(
        "--augment-strong",
        action="store_true",
        help="启用更强在线增强（逆光/遮挡/模糊场景泛化）",
    )
    args = parser.parse_args()

    source_dirs = {
        "低头不看黑板": Path(args.head_down).resolve(),
        "认真听课": Path(args.attentive).resolve(),
        "左右聊天": Path(args.chatting).resolve(),
        "其他行为": Path(args.other).resolve(),
    }

    missing_dirs = [f"{k}: {v}" for k, v in source_dirs.items() if not v.exists()]
    if missing_dirs:
        raise FileNotFoundError("以下目录不存在:\n" + "\n".join(missing_dirs))

    output_root = Path(args.output_root).resolve()
    output_root.mkdir(parents=True, exist_ok=True)

    dataset_root, stats = prepare_dataset(
        source_dirs=source_dirs,
        output_root=output_root,
        val_ratio=args.val_ratio,
        seed=args.seed,
    )
    if args.balance_train:
        added = oversample_train_set(dataset_root, seed=args.seed)
        for cls, inc in added.items():
            stats[cls]["train"] += inc
            stats[cls]["oversampled"] = inc

    print(f"数据集已生成: {dataset_root}")
    for class_name, class_stats in stats.items():
        print(
            f"[{class_name}] total={class_stats['total']} "
            f"train={class_stats['train']} val={class_stats['val']} "
            f"oversampled={class_stats.get('oversampled', 0)}"
        )

    model = YOLO("yolo11n-cls.pt")
    train_kwargs = dict(
        data=str(dataset_root),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        patience=args.patience,
        workers=args.workers,
        project=args.project,
        name=args.name,
        seed=args.seed,
    )
    if args.augment_strong:
        train_kwargs.update(
            hsv_h=0.02,
            hsv_s=0.75,
            hsv_v=0.45,
            degrees=12.0,
            translate=0.12,
            scale=0.55,
            shear=3.0,
            perspective=0.0008,
            flipud=0.0,
            fliplr=0.5,
            mosaic=0.0,
            mixup=0.08,
            erasing=0.25,
        )
        print('[train] 已启用强增强: hsv/旋转/擦除/mixup')
    model.train(**train_kwargs)

    run_dir = Path("runs/classify") / Path(args.project) / args.name
    run_dir.mkdir(parents=True, exist_ok=True)
    with (run_dir / "dataset_stats.json").open("w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)

    print("\n训练完成。最佳模型通常位于:")
    print(f"{Path(args.project) / args.name / 'weights' / 'best.pt'}")


if __name__ == "__main__":
    main()
