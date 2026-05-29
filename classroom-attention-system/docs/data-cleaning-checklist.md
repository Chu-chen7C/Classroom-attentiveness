# 课堂状态分类数据清洗清单

适用模型：`backend/scripts/train_attention_state_classifier.py` 训练出的四分类模型。

目标：减少标签噪声、缩小类别边界重叠、提升 `macro_f1` 和难类召回。

## 0. 跨类别重复巡检（建议最先跑）

在 `backend` 目录执行：

```bash
python scripts/dedupe_attention_dataset.py \
  --roots datasets/attention_cls_fixed uploads \
  --output runs/data_cleaning/dedupe_report
```

重点查看 `hash_conflicts.csv`：同一 MD5 出现在多个类别目录的样本，应从错误类别中删除或移动。

## 1. 先跑自动巡检

在 `backend` 目录执行（将模型路径替换为当前最佳模型）：

```bash
python scripts/mine_misclassified_samples.py \
  --model "runs/classify/runs/attention_cls/attention4cls_v1_quick/weights/best.pt" \
  --data-root "datasets/attention_cls/val" \
  --output-dir "runs/data_cleaning/review_v1" \
  --wrong-conf-min 0.8 \
  --low-conf-max 0.45 \
  --copy-files
```

重点先看：

- `runs/data_cleaning/review_v1/high_conf_wrong/`
- `runs/data_cleaning/review_v1/low_conf_correct/`
- `runs/data_cleaning/review_v1/review_report.csv`

## 2. 人工复核优先级

### P0（必须先处理）

- 高置信误判（`tag=high_conf_wrong`）样本
- 明显错标样本（真实状态与目录类别不一致）
- 重复样本（同一张图多次出现）

### P1（第二批处理）

- 低置信正确（`tag=low_conf_correct`）样本
- 拍摄角度极端、遮挡严重、分辨率过低样本

### P2（可选）

- 背景占比过高、主体不明显样本
- 风格差异极大的素材图（与真实课堂场景偏差大）

## 3. 类别边界规则（统一标注口径）

- `低头不看黑板`：头部明显下倾且视觉焦点离开黑板区域
- `认真听课`：头部朝前，姿态稳定，无明显聊天/分心动作
- `左右聊天`：头部明显侧转并伴随交流姿态
- `其他行为`：无法明确归入前三类，或画面质量不足以判断

标注时不要“凭感觉”，严格按上面定义。

## 4. 每轮清洗后固定动作

0. 再次运行 `dedupe_attention_dataset.py`，确认 `duplicate_hash_conflicts` 为 0 或已人工处理

1. 重新训练（固定随机种子，避免偶然波动；建议 `--imgsz 384`）
2. 重新评估：

```bash
python scripts/evaluate_attention_classifier.py \
  --model "<new_best.pt>" \
  --val-root "datasets/attention_cls/val" \
  --imgsz 224 \
  --conf-thr 0.0
```

3. 记录指标变化（至少记录 `accuracy`、`macro_f1`、每类 recall）

## 5. 验收阈值建议

- `macro_f1 >= 0.70` 可进入小范围试运行
- `macro_f1 >= 0.80` 可考虑上线实验
- 若 `认真听课` recall < 0.65，优先继续清洗该类数据

