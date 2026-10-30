# -*- coding: utf-8 -*-
"""新旧模型抽样推理对比（同一批验证集图片）"""
import os, random
os.chdir(r"d:\专注度\classroom-attention-system\backend")
from pathlib import Path
from ultralytics import YOLO

val_dir = Path(r"datasets/classroom_behavior_detect/images/val")
imgs = sorted([p for p in val_dir.glob("*.*") if p.suffix.lower() in (".jpg", ".jpeg", ".png")])
random.seed(42)
samples = random.sample(imgs, 12)

models = {
    "旧": YOLO(r"runs/detect/runs/detect/classroom_behavior/exp/weights/best.pt"),
    "新": YOLO(r"runs/detect/runs/detect/classroom_behavior/exp_v2/weights/best.pt"),
}

print(f"{'真实标签':<14}{'旧模型预测':<22}{'新模型预测':<22}")
print("-" * 60)
old_ok, new_ok = 0, 0
for p in samples:
    true_label = p.name.split("_pexels")[0]
    line = f"{true_label:<14}"
    for tag in ("旧", "新"):
        m = models[tag]
        r = m.predict(str(p), imgsz=640, conf=0.35, device="cpu", verbose=False)[0]
        preds = [(m.names[int(b.cls)], float(b.conf)) for b in r.boxes]
        preds.sort(key=lambda x: -x[1])
        if preds:
            top = preds[0]
            txt = f"{top[0]}({top[1]:.2f})x{len(preds)}"
            if top[0] == true_label:
                if tag == "旧": old_ok += 1
                else: new_ok += 1
        else:
            txt = "无检出"
        line += f"{txt:<22}"
    print(line)

print("-" * 60)
print(f"Top1 命中率: 旧 {old_ok}/12 = {old_ok/12*100:.1f}%   新 {new_ok}/12 = {new_ok/12*100:.1f}%")
