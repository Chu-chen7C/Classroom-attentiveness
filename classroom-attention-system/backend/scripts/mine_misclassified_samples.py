import argparse
import csv
import json
import shutil
from pathlib import Path
from typing import Dict, List

from ultralytics import YOLO

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def collect_images(directory: Path) -> List[Path]:
    return sorted(
        p for p in directory.rglob("*")
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def mine_samples(
    model_path: Path,
    data_root: Path,
    output_dir: Path,
    imgsz: int,
    wrong_conf_min: float,
    low_conf_max: float,
    copy_files: bool,
) -> Dict:
    model = YOLO(str(model_path))
    class_dirs = sorted([d for d in data_root.iterdir() if d.is_dir()])
    if not class_dirs:
        raise ValueError(f"数据目录下没有类别子目录: {data_root}")

    records = []
    total = 0
    high_conf_wrong = 0
    low_conf_correct = 0

    for cls_dir in class_dirs:
        true_label = cls_dir.name
        for img_path in collect_images(cls_dir):
            total += 1
            pred = model.predict(source=str(img_path), imgsz=imgsz, verbose=False)[0]
            probs = pred.probs
            pred_idx = int(probs.top1)
            pred_label = pred.names[pred_idx]
            conf = float(probs.top1conf)
            is_correct = pred_label == true_label

            record = {
                "image": str(img_path),
                "true_label": true_label,
                "pred_label": pred_label,
                "confidence": round(conf, 4),
                "is_correct": is_correct,
                "tag": "ok",
            }

            if (not is_correct) and conf >= wrong_conf_min:
                record["tag"] = "high_conf_wrong"
                high_conf_wrong += 1
            elif is_correct and conf <= low_conf_max:
                record["tag"] = "low_conf_correct"
                low_conf_correct += 1

            records.append(record)

    ensure_dir(output_dir)
    report_path = output_dir / "review_report.json"
    csv_path = output_dir / "review_report.csv"

    with report_path.open("w", encoding="utf-8") as f:
        json.dump(
            {
                "total": total,
                "high_conf_wrong": high_conf_wrong,
                "low_conf_correct": low_conf_correct,
                "wrong_conf_min": wrong_conf_min,
                "low_conf_max": low_conf_max,
                "records": records,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["image", "true_label", "pred_label", "confidence", "is_correct", "tag"],
        )
        writer.writeheader()
        for r in records:
            writer.writerow(r)

    if copy_files:
        wrong_root = output_dir / "high_conf_wrong"
        low_root = output_dir / "low_conf_correct"
        ensure_dir(wrong_root)
        ensure_dir(low_root)

        for r in records:
            src = Path(r["image"])
            if r["tag"] == "high_conf_wrong":
                dst_dir = wrong_root / f"{r['true_label']}__to__{r['pred_label']}"
                ensure_dir(dst_dir)
                shutil.copy2(src, dst_dir / src.name)
            elif r["tag"] == "low_conf_correct":
                dst_dir = low_root / r["true_label"]
                ensure_dir(dst_dir)
                shutil.copy2(src, dst_dir / src.name)

    return {
        "report_path": str(report_path),
        "csv_path": str(csv_path),
        "total": total,
        "high_conf_wrong": high_conf_wrong,
        "low_conf_correct": low_conf_correct,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="半自动挖掘高置信误判样本，辅助数据清洗")
    parser.add_argument("--model", required=True, help="模型路径（best.pt）")
    parser.add_argument("--data-root", required=True, help="待巡检数据根目录（按类别分子目录）")
    parser.add_argument("--output-dir", default="runs/data_cleaning/review_v1", help="输出目录")
    parser.add_argument("--imgsz", type=int, default=384, help="推理尺寸")
    parser.add_argument("--wrong-conf-min", type=float, default=0.8, help="高置信误判阈值")
    parser.add_argument("--low-conf-max", type=float, default=0.45, help="低置信正确阈值")
    parser.add_argument("--copy-files", action="store_true", help="是否复制样本到复核目录")
    args = parser.parse_args()

    result = mine_samples(
        model_path=Path(args.model).resolve(),
        data_root=Path(args.data_root).resolve(),
        output_dir=Path(args.output_dir).resolve(),
        imgsz=args.imgsz,
        wrong_conf_min=args.wrong_conf_min,
        low_conf_max=args.low_conf_max,
        copy_files=args.copy_files,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
