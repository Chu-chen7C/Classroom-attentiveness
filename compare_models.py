# -*- coding: utf-8 -*-
"""新旧检测模型逐类对比"""
import os
os.chdir(r"d:\专注度\classroom-attention-system\backend")
from ultralytics import YOLO

DATA = r"datasets/classroom_behavior_detect/data.yaml"
MODELS = {
    "旧模型 exp":      r"runs/detect/runs/detect/classroom_behavior/exp/weights/best.pt",
    "新模型 exp_v2":   r"runs/detect/runs/detect/classroom_behavior/exp_v2/weights/best.pt",
}

results = {}
for tag, path in MODELS.items():
    m = YOLO(path)
    r = m.val(data=DATA, imgsz=640, batch=8, device="cpu", verbose=False, plots=False)
    per_class = {}
    # 只统计验证集中真实存在的类别
    present = sorted(set(int(c) for c in r.box.ap_class_index))
    for idx_pos, cls_id in enumerate(present):
        per_class[m.names[cls_id]] = float(r.box.ap50[idx_pos])
    results[tag] = {
        "mAP50": float(r.box.map50),
        "mAP50-95": float(r.box.map),
        "P": float(r.box.mp),
        "R": float(r.box.mr),
        "per_class": per_class,
    }

print("=" * 62)
print(f"{'指标':<14}{'旧模型 exp':<20}{'新模型 exp_v2':<20}")
print("=" * 62)
for k in ["mAP50", "mAP50-95", "P", "R"]:
    old = results["旧模型 exp"][k]
    new = results["新模型 exp_v2"][k]
    arrow = "↑" if new > old else ("↓" if new < old else "=")
    print(f"{k:<14}{old:<20.4f}{new:<20.4f}{arrow}")

print("\n各类别 AP@0.5（仅验证集中有标注的类）:")
all_cls = set()
for v in results.values():
    all_cls |= set(v["per_class"].keys())
for c in sorted(all_cls):
    o = results["旧模型 exp"]["per_class"].get(c, 0)
    n = results["新模型 exp_v2"]["per_class"].get(c, 0)
    arrow = "↑" if n > o else ("↓" if n < o else "=")
    print(f"  {c:<12s} 旧={o:.4f}  新={n:.4f}  {arrow}")
