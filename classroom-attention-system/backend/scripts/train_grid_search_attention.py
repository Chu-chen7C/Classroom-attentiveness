import argparse
import json
from pathlib import Path
from typing import List, Dict

from ultralytics import YOLO

from evaluate_attention_classifier import evaluate


def parse_grid(grid_json: str) -> List[Dict]:
    data = json.loads(grid_json)
    if not isinstance(data, list) or not data:
        raise ValueError("grid-json 必须是非空列表")
    for i, item in enumerate(data):
        if not isinstance(item, dict):
            raise ValueError(f"grid-json 第{i}项不是对象")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description="在固定评测集上网格搜索课堂状态分类参数")
    parser.add_argument("--dataset-root", required=True, help="固定数据集根目录（含 train/val）")
    parser.add_argument("--project", default="runs/attention_cls_grid", help="训练输出目录")
    parser.add_argument("--base-name", default="grid", help="实验名称前缀")
    parser.add_argument("--seed", type=int, default=42, help="随机种子")
    parser.add_argument("--imgsz", type=int, default=384, help="图像尺寸（默认 384）")
    parser.add_argument(
        "--grid-json",
        default="",
        help='参数网格JSON，例如: [{"epochs":20,"batch":16,"patience":10},{"epochs":30,"batch":16,"patience":12}]',
    )
    parser.add_argument("--grid-file", default="", help="参数网格JSON文件路径（优先于 --grid-json）")
    parser.add_argument("--output", default="runs/attention_cls_grid/grid_summary.json", help="汇总输出路径")
    args = parser.parse_args()

    dataset_root = Path(args.dataset_root).resolve()
    val_root = dataset_root / "val"
    if not (dataset_root / "train").exists() or not val_root.exists():
        raise FileNotFoundError(f"dataset-root 必须包含 train/val: {dataset_root}")

    if args.grid_file:
        grid_text = Path(args.grid_file).resolve().read_text(encoding="utf-8")
    else:
        grid_text = args.grid_json
    if not grid_text.strip():
        raise ValueError("请提供 --grid-json 或 --grid-file")
    grid = parse_grid(grid_text)
    results = []
    best = None

    for idx, conf in enumerate(grid, start=1):
        epochs = int(conf.get("epochs", 20))
        batch = int(conf.get("batch", 16))
        patience = int(conf.get("patience", 10))
        workers = int(conf.get("workers", 0))
        lr0 = float(conf.get("lr0", 0.01))
        lrf = float(conf.get("lrf", 0.01))

        run_name = f"{args.base_name}_{idx:02d}_e{epochs}_b{batch}_p{patience}"
        model = YOLO("yolov8n-cls.pt")
        model.train(
            data=str(dataset_root),
            epochs=epochs,
            imgsz=args.imgsz,
            batch=batch,
            patience=patience,
            workers=workers,
            lr0=lr0,
            lrf=lrf,
            seed=args.seed,
            project=args.project,
            name=run_name,
        )

        model_path = Path("runs/classify") / Path(args.project) / run_name / "weights" / "best.pt"
        report = evaluate(model_path.resolve(), val_root, imgsz=args.imgsz, conf_thr=0.0)
        item = {
            "run_name": run_name,
            "model_path": str(model_path),
            "params": {
                "epochs": epochs,
                "batch": batch,
                "patience": patience,
                "workers": workers,
                "lr0": lr0,
                "lrf": lrf,
            },
            "accuracy": report["accuracy"],
            "macro_f1": report["macro_f1"],
        }
        results.append(item)
        if best is None or item["macro_f1"] > best["macro_f1"]:
            best = item

    summary = {
        "dataset_root": str(dataset_root),
        "results": results,
        "best": best,
    }
    out = Path(args.output).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
