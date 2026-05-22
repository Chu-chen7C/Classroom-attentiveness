import argparse
import json
import random
import shutil
from pathlib import Path
from typing import Dict, List

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def collect_images(directory: Path) -> List[Path]:
    return sorted(
        p for p in directory.rglob("*")
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="创建固定训练/验证划分（后续实验复用）")
    parser.add_argument("--head-down", required=True, help="低头不看黑板目录")
    parser.add_argument("--attentive", required=True, help="认真听课目录")
    parser.add_argument("--chatting", required=True, help="左右聊天目录")
    parser.add_argument("--other", required=True, help="其他行为目录")
    parser.add_argument("--output-root", default="datasets/attention_cls_fixed", help="输出数据集目录")
    parser.add_argument("--val-ratio", type=float, default=0.2, help="验证集占比")
    parser.add_argument("--seed", type=int, default=42, help="随机种子")
    parser.add_argument("--force", action="store_true", help="若目录存在则覆盖")
    args = parser.parse_args()

    source_dirs = {
        "低头不看黑板": Path(args.head_down).resolve(),
        "认真听课": Path(args.attentive).resolve(),
        "左右聊天": Path(args.chatting).resolve(),
        "其他行为": Path(args.other).resolve(),
    }
    for k, v in source_dirs.items():
        if not v.exists():
            raise FileNotFoundError(f"目录不存在: {k} -> {v}")

    out_root = Path(args.output_root).resolve()
    if out_root.exists():
        if not args.force:
            raise FileExistsError(f"输出目录已存在，请加 --force 覆盖: {out_root}")
        shutil.rmtree(out_root)
    (out_root / "train").mkdir(parents=True, exist_ok=True)
    (out_root / "val").mkdir(parents=True, exist_ok=True)

    rng = random.Random(args.seed)
    stats: Dict[str, Dict[str, int]] = {}
    split_manifest = []

    for class_name, src_dir in source_dirs.items():
        images = collect_images(src_dir)
        if len(images) < 2:
            raise ValueError(f"类别样本过少: {class_name} ({len(images)})")
        rng.shuffle(images)
        val_count = max(1, int(len(images) * args.val_ratio))
        val_set = images[:val_count]
        train_set = images[val_count:]

        train_dir = out_root / "train" / class_name
        val_dir = out_root / "val" / class_name
        train_dir.mkdir(parents=True, exist_ok=True)
        val_dir.mkdir(parents=True, exist_ok=True)

        for src in train_set:
            shutil.copy2(src, train_dir / src.name)
            split_manifest.append({"class": class_name, "split": "train", "src": str(src), "name": src.name})
        for src in val_set:
            shutil.copy2(src, val_dir / src.name)
            split_manifest.append({"class": class_name, "split": "val", "src": str(src), "name": src.name})

        stats[class_name] = {"total": len(images), "train": len(train_set), "val": len(val_set)}

    meta = {
        "seed": args.seed,
        "val_ratio": args.val_ratio,
        "stats": stats,
        "manifest_count": len(split_manifest),
    }
    (out_root / "split_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_root / "split_manifest.json").write_text(
        json.dumps(split_manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps({"dataset_root": str(out_root), "stats": stats}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
