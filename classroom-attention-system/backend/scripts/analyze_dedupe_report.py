"""
解读 dedupe_attention_dataset.py 输出，生成可执行的清洗建议。

用法:
  python scripts/analyze_dedupe_report.py --input runs/data_cleaning/dedupe_report
"""
import argparse
import json
from collections import Counter
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="分析跨类重复样本报告")
    parser.add_argument("--input", default="runs/data_cleaning/dedupe_report", help="dedupe 报告目录")
    parser.add_argument("--output", default="", help="分析结果 JSON（默认同目录 analysis.json）")
    args = parser.parse_args()

    backend = Path(__file__).resolve().parents[1]
    report_dir = (backend / args.input).resolve()
    hash_path = report_dir / "hash_conflicts.json"
    if not hash_path.exists():
        raise FileNotFoundError(f"请先运行 dedupe_attention_dataset.py，缺少: {hash_path}")

    hash_conf = json.loads(hash_path.read_text(encoding="utf-8"))
    summary_path = report_dir / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}

    pair_cnt: Counter = Counter()
    label_involved: Counter = Counter()
    split_leak_groups = 0
    cross_class_groups = 0
    files_per_conflict = []
    pexels_files = 0
    uploads_refs = 0
    datasets_refs = 0

    for item in hash_conf:
        labels = tuple(sorted(item["labels"]))
        pair_cnt[labels] += 1
        splits = item.get("splits") or []
        if len(splits) > 1:
            split_leak_groups += 1
        if len(item["labels"]) > 1:
            cross_class_groups += 1
        for lb in item["labels"]:
            label_involved[lb] += 1
        files_per_conflict.append(len(item["files"]))
        for f in item["files"]:
            fl = f.lower().replace("\\", "/")
            if "pexels" in fl:
                pexels_files += 1
            if "/uploads/" in fl:
                uploads_refs += 1
            if "/datasets/" in fl:
                datasets_refs += 1

    total_files = sum(files_per_conflict)
    analysis = {
        "source_summary": summary,
        "hash_conflict_groups": len(hash_conf),
        "cross_class_conflict_groups": cross_class_groups,
        "train_val_leak_groups": split_leak_groups,
        "files_in_conflicts_total": total_files,
        "labels_in_conflicts": dict(label_involved.most_common()),
        "top_label_pairs": [
            {"labels": list(p), "groups": c} for p, c in pair_cnt.most_common(15)
        ],
        "pexels_files_in_conflicts": pexels_files,
        "path_refs": {"uploads": uploads_refs, "datasets": datasets_refs},
        "recommendations": [
            "同一 MD5 只保留一个类别：优先保留与画面语义最匹配的标签目录",
            "删除 uploads 与 datasets 之间的重复拷贝，避免训练/验证集泄漏",
            "网图(pexels)若与真实教室差异大，建议整体移出或单独做增强集",
            "清洗后重新运行 dedupe，直到 duplicate_hash_conflicts 接近 0",
            "使用 --imgsz 384 重新训练，并设置 ATTENTION_CLS_MODEL_PATH 指向新 best.pt",
        ],
    }

    out_path = Path(args.output) if args.output else report_dir / "analysis.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=== 去重报告分析 ===")
    print(f"冲突组数: {analysis['hash_conflict_groups']}")
    print(f"  - 跨类别错标: {analysis['cross_class_conflict_groups']}")
    print(f"  - train/val 泄漏: {analysis['train_val_leak_groups']}")
    print(f"冲突涉及文件条目: {analysis['files_in_conflicts_total']}")
    print("各类别卷入冲突次数:")
    for k, v in label_involved.most_common():
        print(f"  {k}: {v}")
    print("最常见标签对:")
    for row in analysis["top_label_pairs"][:8]:
        print(f"  {' + '.join(row['labels'])}: {row['groups']} 组")
    print(f"pexels 相关: {pexels_files}/{total_files}")
    print(f"\n详细分析已写入: {out_path}")


if __name__ == "__main__":
    main()
