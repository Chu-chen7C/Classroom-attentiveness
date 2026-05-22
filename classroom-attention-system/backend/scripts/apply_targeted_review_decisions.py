import argparse
import json
import shutil
from pathlib import Path
from typing import Dict, List


def index_uploads(uploads_root: Path) -> Dict[str, List[Path]]:
    mapping: Dict[str, List[Path]] = {}
    for f in uploads_root.rglob("*"):
        if f.is_file():
            mapping.setdefault(f.name, []).append(f)
    return mapping


def main() -> None:
    parser = argparse.ArgumentParser(description="应用定向复核包中的删除决策到上传源数据")
    parser.add_argument("--summary", required=True, help="targeted_review_summary.json 路径")
    parser.add_argument("--review-root", required=True, help="targeted_review_v1 目录")
    parser.add_argument("--uploads-root", required=True, help="uploads 目录")
    parser.add_argument("--backup-root", default="runs/data_cleaning/backup_v3_targeted", help="备份目录")
    parser.add_argument("--dry-run", action="store_true", help="仅预览，不执行删除")
    args = parser.parse_args()

    summary_path = Path(args.summary).resolve()
    review_root = Path(args.review_root).resolve()
    uploads_root = Path(args.uploads_root).resolve()
    backup_root = Path(args.backup_root).resolve()
    backup_root.mkdir(parents=True, exist_ok=True)

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    resolved_items = summary.get("resolved_items", [])
    upload_idx = index_uploads(uploads_root)

    removed = 0
    kept = 0
    skipped = 0
    details = []

    for item in resolved_items:
        copied_to = item.get("copied_to", "")
        if not copied_to:
            skipped += 1
            continue

        review_file = Path(copied_to)
        src_name = review_file.name
        still_exists = review_file.exists()
        matches = upload_idx.get(src_name, [])

        if still_exists:
            kept += 1
            details.append({"file": src_name, "action": "keep"})
            continue

        # 用户删了定向复核包中的文件 -> 从 uploads 删除
        if len(matches) != 1:
            skipped += 1
            details.append({"file": src_name, "action": "skip_ambiguous", "match_count": len(matches)})
            continue

        src = matches[0]
        backup_dst = backup_root / src.relative_to(uploads_root)
        backup_dst.parent.mkdir(parents=True, exist_ok=True)
        if not args.dry_run:
            shutil.copy2(src, backup_dst)
            src.unlink()
        removed += 1
        details.append({"file": src_name, "action": "remove", "src": str(src), "backup": str(backup_dst)})

    out = review_root / "apply_targeted_decisions_summary.json"
    result = {
        "kept": kept,
        "removed": removed,
        "skipped": skipped,
        "dry_run": bool(args.dry_run),
        "backup_root": str(backup_root),
        "details": details,
    }
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "details"}, ensure_ascii=False, indent=2))
    print(f"详情已写入: {out}")


if __name__ == "__main__":
    main()
