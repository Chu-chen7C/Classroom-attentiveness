# YOLO11n 统一架构与训练指南

## 运行时架构（方案 A）

| 模块 | 模型 | 作用 |
|------|------|------|
| 人体 + 姿态 | `yolo11n-pose.pt` | 人体框、17 关键点、可选 ByteTrack |
| 人脸检测 | `face_detection_yunet_2023mar.onnx` | YuNet |
| 人脸识别 | `face_recognition_sface_2021dec.onnx` | SFace 128D |
| 专注四分类 | 自训练 `best.pt`（基座 `yolo11n-cls.pt`） | 认真听课 / 低头 / 聊天 / 其他 |
| 行为检测（可选） | 自训练 `best.pt`（基座 `yolo11n.pt`） | 笔/本/举手/手机等 8 类 |

已移除：`yolov10n.pt` 独立人体检测（与 pose 重复）。

### 环境变量（`.env`）

```env
VISION_POSE_MODEL=yolo11n-pose.pt
VISION_POSE_IMGSZ=640
VISION_POSE_CONF=0.25
VISION_POSE_IOU=0.45
VISION_POSE_USE_TRACK=true

ATTENTION_CLS_ENABLED=true
# 重训后更新路径
ATTENTION_CLS_MODEL_PATH=runs/classify/runs/attention_cls/<your_run>/weights/best.pt

BEHAVIOR_DET_ENABLED=true
# 训练 8 类检测器后设置
BEHAVIOR_DET_MODEL_PATH=runs/detect/classroom_behavior/<run>/weights/best.pt
```

旧变量 `VISION_YOLO_*` 仍可作为 `VISION_POSE_*` 的别名，建议迁移到新名称。

### 预下载权重

```bash
cd backend
pip install -r requirements.txt
python scripts/download_models.py
python scripts/download_models.py --yolo11
```

---

## 1. 专注四分类（必训，提升行为准确率）

按四类目录准备图片后：

**（推荐）复杂场景离线增强** — 逆光 / 遮挡 / 运动模糊：

```bash
cd backend
python scripts/augment_attention_dataset.py \
  --source uploads/低头不看黑板 \
  --class-name 低头不看黑板 \
  --output datasets/raw/head_down_aug \
  --variants 3
```

对「认真听课 / 聊天 / 其他」目录重复上述命令，再用于训练。

```bash
cd backend
python scripts/train_attention_state_classifier.py \
  --head-down datasets/raw/head_down \
  --attentive datasets/raw/attentive \
  --chatting datasets/raw/chatting \
  --other datasets/raw/other \
  --epochs 60 \
  --imgsz 384 \
  --augment-strong \
  --name attention4cls_v7_yolo11
```

训练完成后离线评估：

```bash
python scripts/evaluate_attention_classifier.py \
  --model runs/classify/runs/attention_cls/exp/weights/best.pt \
  --data datasets/attention_cls/val
```

```bash
cd backend
python scripts/train_attention_state_classifier.py \
  --head-down datasets/raw/head_down \
  --attentive datasets/raw/attentive \
  --chatting datasets/raw/chatting \
  --other datasets/raw/other \
  --epochs 60 \
  --imgsz 384 \
  --name attention4cls_v7_yolo11
```

训练完成后将 `runs/classify/.../weights/best.pt` 写入 `ATTENTION_CLS_MODEL_PATH`，**建议用 YOLO11 从头训练一版**，不要直接沿用 v8 训练的 `best.pt`。

---

## 2. 课堂行为 8 类检测（可选，笔/手机/举手等）

```bash
# 准备 YOLO 数据集
python scripts/prepare_behavior_yolo_dataset.py \
  --output datasets/classroom_behavior_detect

# 训练（基座 yolo11n.pt）
python scripts/train_classroom_behavior_detector.py \
  --data datasets/classroom_behavior_detect/data.yaml \
  --base-model yolo11n.pt \
  --epochs 80 \
  --imgsz 960
```

小目标（笔、本）可用迁移脚本：

```bash
python scripts/train_behavior_transfer_pen_book.py \
  --pen-book-data datasets/pen_book_transfer/data.yaml \
  --full-data datasets/classroom_behavior_detect/data.yaml \
  --coco-model yolo11n.pt
```

---

## 3. 验证与上线检查

1. `GET /api/face/health` → `yolo11_pose: true`、`pose_loaded: true`
2. 实时监控：多人场景下 `person_track_id` 应稳定（`VISION_POSE_USE_TRACK=true`）
3. 对比重训前后：低头/聊天/举手样本的窗内融合分（`ATTENTION_CLS_FUSION_WINDOW_SEC`）

---

## 4. 行为识别策略（骨架 + 笔/手机）

监控默认启用以下策略（见 `.env.example`）：

| 行为 | 触发条件 |
|------|----------|
| 低头 | 骨架 pitch / 鼻—肩 + 可选几何；骨架可靠时不单靠脸框宽高 |
| 左右聊天 | 偏航角或转头关键点或 `turn_head` 检测；分类器单独不足以触发 |
| 举手 | 腕高于肩（骨架可靠时优先） |
| 写字 | **必须检测到 pen**（`BEHAVIOR_REQUIRE_PEN_FOR_WRITING=true`） |
| 玩手机 | **必须检测到 phone** 且持续 ≥ `BEHAVIOR_PHONE_USE_DURATION_SEC` |

写字/玩手机依赖 **阶段 B 行为检测模型**（`BEHAVIOR_DET_MODEL_PATH`）。未训练前这两项不会触发，请先完成第 2 节训练并配置路径。

## 5. 从 YOLOv8/v10 迁移注意

- 删除或不再依赖 `backend/models/yolov10n.pt`
- 保留 `yolov8n-pose.pt` 仅作 `_pose_weight_candidates` 回退，生产请放 `yolo11n-pose.pt`
- 分类器与行为检测器需用 **YOLO11 基座重新训练** 后再替换 `.env` 路径
