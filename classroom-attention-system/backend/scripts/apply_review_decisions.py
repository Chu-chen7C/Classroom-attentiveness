import argparse
import json
import shutil
from pathlib import Path
from typing import Dict, List


def collect_review_state(review_root: Path, tag: str, true_label: str, pred_label: str, original_name: str) -> Dict:
    if tag == "high_conf_wrong":
        subdir = review_root / "high_conf_wrong" / f"{true_label}__to__{pred_label}"
    else:
        subdir = review_root / "low_conf_correct" / true_label

    if not subdir.exists():
        return {"status": "missing_subdir", "renamed_to": ""}

    candidates = [p for p in subdir.iterdir() if p.is_file()]
    exact = [p for p in candidates if p.name == original_name]
    if exact:
        return {"status": "unchanged", "renamed_to": ""}

    same_stem = [p for p in candidates if p.suffix.lower() == Path(original_name).suffix.lower()]
    if not same_stem:
        return {"status": "deleted", "renamed_to": ""}

    # 只取第一个重命名候选，避免过度自动化误操作
    return {"status": "renamed", "renamed_to": same_stem[0].name}


def index_uploads(uploads_root: Path) -> Dict[str, List[Path]]:
    mapping: Dict[str, List[Path]] = {}
    for p in uploads_root.rglob("*"):
        if p.is_file():
            mapping.setdefault(p.name, []).append(p)
    return mapping


def main() -> None:
    parser = argparse.ArgumentParser(description="应用人工复核结果到上传训练源数据")
    parser.add_argument("--report", required=True, help="review_report.json 路径")
    parser.add_argument("--review-root", required=True, help="review_v1 根目录")
    parser.add_argument("--uploads-root", required=True, help="上传源数据根目录")
    parser.add_argument("--backup-root", default="runs/data_cleaning/backup_v1", help="问题样本备份目录")
    parser.add_argument("--dry-run", action="store_true", help="仅预览，不实际删除/移动")
    args = parser.parse_args()

    report_path = Path(args.report).resolve()
    review_root = Path(args.review_root).resolve()
    uploads_root = Path(args.uploads_root).resolve()
    backup_root = Path(args.backup_root).resolve()
    backup_root.mkdir(parents=True, exist_ok=True)

    report = json.loads(report_path.read_text(encoding="utf-8"))
    records = report.get("records", [])
    name_index = index_uploads(uploads_root)

    processed = 0
    removed = 0
    ambiguous = 0
    unchanged = 0
    skipped = 0
    decisions = []

    for r in records:
        if r.get("tag") not in {"high_conf_wrong", "low_conf_correct"}:
            continue

        original_path = Path(r["image"])
        original_name = original_path.name
        review_state = collect_review_state(
            review_root=review_root,
            tag=r["tag"],
            true_label=r["true_label"],
            pred_label=r["pred_label"],
            original_name=original_name,
        )

        processed += 1
        if review_state["status"] == "unchanged":
            unchanged += 1
            decisions.append({"image": r["image"], "action": "keep"})
            continue

        if review_state["status"] in {"deleted", "renamed", "missing_subdir"}:
            matches = name_index.get(original_name, [])
            if len(matches) != 1:
                ambiguous += 1
                decisions.append(
                    {
                        "image": r["image"],
                        "action": "skip_ambiguous",
                        "match_count": len(matches),
                        "review_status": review_state["status"],
                        "renamed_to": review_state.get("renamed_to", ""),
                    }
                )
                continue

            src = matches[0]
            backup_dst = backup_root / src.relative_to(uploads_root)
            backup_dst.parent.mkdir(parents=True, exist_ok=True)
            if not args.dry_run:
                shutil.copy2(src, backup_dst)
                src.unlink()
            removed += 1
            decisions.append(
                {
                    "image": r["image"],
                    "action": "remove_from_uploads",
                    "removed_path": str(src),
                    "backup_path": str(backup_dst),
                    "review_status": review_state["status"],
                    "renamed_to": review_state.get("renamed_to", ""),
                }
            )
            continue

        skipped += 1
        decisions.append({"image": r["image"], "action": "skip", "review_status": review_state["status"]})

    summary = {
        "processed_review_items": processed,
        "unchanged_keep": unchanged,
        "removed_from_uploads": removed,
        "ambiguous_skipped": ambiguous,
        "other_skipped": skipped,
        "dry_run": bool(args.dry_run),
        "backup_root": str(backup_root),
        "decisions": decisions,
    }
    out = review_root / "apply_decisions_summary.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "decisions"}, ensure_ascii=False, indent=2))
    print(f"详情已写入: {out}")


if __name__ == "__main__":
    main()
