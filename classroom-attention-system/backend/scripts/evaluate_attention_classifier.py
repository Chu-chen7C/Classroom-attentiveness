import argparse
import json
from pathlib import Path
from typing import Dict, List

from ultralytics import YOLO

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def collect_images(directory: Path) -> List[Path]:
    return sorted(
        p for p in directory.rglob("*")
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )


def safe_div(a: float, b: float) -> float:
    return (a / b) if b else 0.0


def evaluate(model_path: Path, val_root: Path, imgsz: int, conf_thr: float) -> Dict:
    model = YOLO(str(model_path))
    classes = sorted([d.name for d in val_root.iterdir() if d.is_dir()])
    if not classes:
        raise ValueError(f"验证集目录无类别子目录: {val_root}")

    name_to_idx = {name: i for i, name in enumerate(classes)}
    cm = [[0 for _ in classes] for _ in classes]  # rows=true, cols=pred
    records = []

    total = 0
    for cls_name in classes:
        cls_dir = val_root / cls_name
        for img_path in collect_images(cls_dir):
            total += 1
            pred = model.predict(source=str(img_path), imgsz=imgsz, verbose=False)[0]
            probs = pred.probs
            pred_idx = int(probs.top1)
            pred_name = pred.names[pred_idx]
            pred_conf = float(probs.top1conf)

            true_idx = name_to_idx[cls_name]
            if pred_conf < conf_thr:
                pred_name = "其他行为"
                pred_idx = name_to_idx.get(pred_name, pred_idx)

            cm[true_idx][pred_idx] += 1
            records.append(
                {
                    "image": str(img_path),
                    "true": cls_name,
                    "pred": pred_name,
                    "confidence": round(pred_conf, 4),
                }
            )

    per_class = {}
    f1_sum = 0.0
    for i, cls_name in enumerate(classes):
        tp = cm[i][i]
        fp = sum(cm[r][i] for r in range(len(classes)) if r != i)
        fn = sum(cm[i][c] for c in range(len(classes)) if c != i)
        precision = safe_div(tp, tp + fp)
        recall = safe_div(tp, tp + fn)
        f1 = safe_div(2 * precision * recall, precision + recall)
        per_class[cls_name] = {
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "support": int(sum(cm[i])),
        }
        f1_sum += f1

    correct = sum(cm[i][i] for i in range(len(classes)))
    macro_f1 = safe_div(f1_sum, len(classes))
    accuracy = safe_div(correct, total)
    return {
        "total": total,
        "accuracy": round(accuracy, 4),
        "macro_f1": round(macro_f1, 4),
        "classes": classes,
        "confusion_matrix": cm,
        "per_class": per_class,
        "records": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="评估课堂状态分类模型（含宏平均F1和混淆矩阵）")
    parser.add_argument("--model", required=True, help="best.pt 模型路径")
    parser.add_argument("--val-root", required=True, help="验证集根目录（下含每个类别子目录）")
    parser.add_argument("--imgsz", type=int, default=384, help="推理尺寸")
    parser.add_argument("--conf-thr", type=float, default=0.0, help="低置信度阈值，低于阈值可回退到其他行为")
    parser.add_argument("--output", default="", help="可选：输出评估json文件路径")
    args = parser.parse_args()

    report = evaluate(
        model_path=Path(args.model).resolve(),
        val_root=Path(args.val_root).resolve(),
        imgsz=args.imgsz,
        conf_thr=args.conf_thr,
    )
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
