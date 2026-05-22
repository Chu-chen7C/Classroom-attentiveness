"""
扫描专注度分类数据集/上传目录，找出跨类别重复文件（同名或内容哈希相同）。

用法（在 backend 目录）:
  python scripts/dedupe_attention_dataset.py \
    --roots datasets/attention_cls_fixed uploads \
    --output runs/data_cleaning/dedupe_report
"""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def file_hash(path: Path, chunk: int = 65536) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        while True:
            block = f.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def _is_class_leaf_dir(path: Path) -> bool:
    """目录下直接包含图片则视为类别叶子目录。"""
    if not path.is_dir():
        return False
    for child in path.iterdir():
        if child.is_file() and child.suffix.lower() in IMAGE_EXTENSIONS:
            return True
    return False


def collect_labeled_images(root: Path) -> List[Dict]:
    rows = []
    if not root.exists():
        return rows

    # 常见布局: root/train/<class>/*.jpg 或 root/<class>/*.jpg
    split_dirs = [d for d in root.iterdir() if d.is_dir() and d.name in ("train", "val", "test")]
    if split_dirs:
        for split_dir in sorted(split_dirs):
            for class_dir in sorted(split_dir.iterdir()):
                if not class_dir.is_dir() or not _is_class_leaf_dir(class_dir):
                    continue
                label = class_dir.name
                split_name = split_dir.name
                for img in class_dir.rglob("*"):
                    if img.is_file() and img.suffix.lower() in IMAGE_EXTENSIONS:
                        rows.append({
                            "path": img.resolve(),
                            "label": label,
                            "split": split_name,
                            "name": img.name.lower(),
                        })
        return rows

    for class_dir in sorted(root.iterdir()):
        if not class_dir.is_dir() or not _is_class_leaf_dir(class_dir):
            continue
        label = class_dir.name
        for img in class_dir.rglob("*"):
            if img.is_file() and img.suffix.lower() in IMAGE_EXTENSIONS:
                rows.append({
                    "path": img.resolve(),
                    "label": label,
                    "split": "",
                    "name": img.name.lower(),
                })
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="专注度数据集跨类去重巡检")
    parser.add_argument(
        "--roots",
        nargs="+",
        default=["datasets/attention_cls_fixed", "uploads"],
        help="待扫描根目录（每目录下按类别子文件夹组织）",
    )
    parser.add_argument("--output", default="runs/data_cleaning/dedupe_report", help="报告输出目录")
    args = parser.parse_args()

    backend = Path(__file__).resolve().parents[1]
    all_rows: List[Dict] = []
    for rel in args.roots:
        root = (backend / rel).resolve()
        all_rows.extend(collect_labeled_images(root))

    by_name: Dict[str, List[Dict]] = defaultdict(list)
    by_hash: Dict[str, List[Dict]] = defaultdict(list)
    for row in all_rows:
        by_name[row["name"]].append(row)
        try:
            digest = file_hash(row["path"])
        except OSError:
            continue
        row["md5"] = digest
        by_hash[digest].append(row)

    conflicts_name = []
    conflicts_hash = []
    for name, items in by_name.items():
        labels: Set[str] = {i["label"] for i in items}
        splits: Set[str] = {i.get("split", "") for i in items if i.get("split")}
        # 同一文件同时出现在 train 与 val 也视为需处理的数据泄漏
        cross_split = len(splits) > 1
        if len(labels) > 1 or cross_split:
            conflicts_name.append({
                "key": name,
                "labels": sorted(labels),
                "splits": sorted(splits),
                "files": [str(i["path"]) for i in items],
            })

    for digest, items in by_hash.items():
        labels = {i["label"] for i in items}
        splits = {i.get("split", "") for i in items if i.get("split")}
        cross_split = len(splits) > 1
        if len(labels) > 1 or cross_split:
            conflicts_hash.append({
                "md5": digest,
                "labels": sorted(labels),
                "splits": sorted(splits),
                "files": [str(i["path"]) for i in items],
            })

    out_dir = (backend / args.output).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    summary = {
        "total_images": len(all_rows),
        "duplicate_name_conflicts": len(conflicts_name),
        "duplicate_hash_conflicts": len(conflicts_hash),
    }
    with (out_dir / "summary.json").open("w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    with (out_dir / "name_conflicts.json").open("w", encoding="utf-8") as f:
        json.dump(conflicts_name, f, ensure_ascii=False, indent=2)
    with (out_dir / "hash_conflicts.json").open("w", encoding="utf-8") as f:
        json.dump(conflicts_hash, f, ensure_ascii=False, indent=2)

    csv_path = out_dir / "hash_conflicts.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["md5", "labels", "file"])
        for item in conflicts_hash:
            for fp in item["files"]:
                writer.writerow([item["md5"], "|".join(item["labels"]), fp])

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"报告已写入: {out_dir}")


if __name__ == "__main__":
    main()
