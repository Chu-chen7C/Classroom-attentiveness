import argparse
import csv
import json
import shutil
from pathlib import Path
from typing import Dict, List, Tuple


def load_report(path: Path) -> Dict:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_pairs(pairs: List[str]) -> List[Tuple[str, str]]:
    out = []
    for p in pairs:
        if "->" not in p:
            continue
        a, b = p.split("->", 1)
        out.append((a.strip(), b.strip()))
    return out


def index_uploads(uploads_root: Path) -> Dict[str, List[Path]]:
    mapping: Dict[str, List[Path]] = {}
    for f in uploads_root.rglob("*"):
        if f.is_file():
            mapping.setdefault(f.name, []).append(f)
    return mapping


def main() -> None:
    parser = argparse.ArgumentParser(description="按混淆对构建定向清洗复核包")
    parser.add_argument("--report", required=True, help="eval_report.json 路径")
    parser.add_argument("--uploads-root", required=True, help="上传目录")
    parser.add_argument("--out-dir", default="runs/data_cleaning/targeted_review_v1", help="输出目录")
    parser.add_argument(
        "--pair",
        action="append",
        default=[],
        help="混淆对，格式: 真类->预测类，可重复传入",
    )
    parser.add_argument("--min-confidence", type=float, default=0.5, help="最低置信度")
    args = parser.parse_args()

    report = load_report(Path(args.report).resolve())
    uploads_root = Path(args.uploads_root).resolve()
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    pairs = parse_pairs(args.pair)
    if not pairs:
        pairs = [("认真听课", "其他行为"), ("其他行为", "认真听课")]

    upload_index = index_uploads(uploads_root)
    picked = []
    unresolved = []

    for r in report.get("records", []):
        t = r.get("true")
        p = r.get("pred")
        c = float(r.get("confidence", 0.0))
        if (t, p) not in pairs:
            continue
        if c < args.min_confidence:
            continue

        src_name = Path(r["image"]).name
        matches = upload_index.get(src_name, [])
        item = {
            "true": t,
            "pred": p,
            "confidence": round(c, 4),
            "dataset_image": r["image"],
            "upload_matches": [str(m) for m in matches],
            "resolved": False,
        }
        if len(matches) == 1:
            src = matches[0]
            dst_dir = out_dir / f"{t}__to__{p}"
            dst_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst_dir / src.name)
            item["resolved"] = True
            item["copied_to"] = str(dst_dir / src.name)
            picked.append(item)
        else:
            unresolved.append(item)

    summary = {
        "pairs": [f"{a}->{b}" for a, b in pairs],
        "min_confidence": args.min_confidence,
        "resolved_count": len(picked),
        "unresolved_count": len(unresolved),
        "resolved_items": picked,
        "unresolved_items": unresolved,
    }

    (out_dir / "targeted_review_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (out_dir / "targeted_review_summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["true", "pred", "confidence", "dataset_image", "resolved", "upload_matches"],
        )
        writer.writeheader()
        for x in picked + unresolved:
            row = {
                "true": x.get("true", ""),
                "pred": x.get("pred", ""),
                "confidence": x.get("confidence", 0.0),
                "dataset_image": x.get("dataset_image", ""),
                "resolved": x.get("resolved", False),
                "upload_matches": ";".join(x.get("upload_matches", [])),
            }
            writer.writerow(row)

    print(
        json.dumps(
            {
                "out_dir": str(out_dir),
                "resolved_count": len(picked),
                "unresolved_count": len(unresolved),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
