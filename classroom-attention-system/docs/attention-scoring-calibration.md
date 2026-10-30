# 专注度窗内加权标定说明

## 公式

在 `ATTENTION_CLS_FUSION_WINDOW_SEC`（默认 3 秒）内：

```
A(t) = S₀ + Σᵢ αᵢ · fᵢ(t)
```

- `S₀`：`ATTENTION_FUSION_BASE_SCORE`（默认 6.0）
- `fᵢ(t)`：第 i 类行为在窗内的置信度加权占比
- `αᵢ`：见下表；低头在 `writing_active` 时使用 `ATTENTION_ALPHA_HEAD_DOWN_WRITING`

| 行为类别 | 默认 α | 含义 |
|----------|--------|------|
| 认真听课 | +2.5 | 强正向 |
| 低头不看黑板 | -1.0 / +1.5（写字） | 情境依赖 |
| 左右聊天 | -2.8 | 强负向 |
| 其他行为 | -0.4 | 轻微负向 |

附加修正：`hand_raised` +0.5；`sleeping_on_desk` 上限 2.0。

## 分档阈值（全系统统一）

| 档位 | 环境变量 | 默认值 |
|------|----------|--------|
| 高专注 | `HIGH_ATTENTION_MIN` | 6.5 |
| 中专注 | `MEDIUM_ATTENTION_MIN` | 3.5 |
| 低专注 | &lt; 中专注阈值 | — |

监控、API、SQL 汇总均通过 `app.services.attention_scoring` 读取同一配置。

## 推荐 .env 片段（默认标定）

```env
HIGH_ATTENTION_MIN=6.5
MEDIUM_ATTENTION_MIN=3.5
ATTENTION_FUSION_BASE_SCORE=6.8
ATTENTION_ALPHA_ATTENTIVE=2.8
ATTENTION_ALPHA_HEAD_DOWN=-0.3
ATTENTION_ALPHA_HEAD_DOWN_WRITING=1.8
ATTENTION_ALPHA_CHAT=-2.2
ATTENTION_ALPHA_OTHER=0.0
ATTENTION_CLS_BLEND_WEIGHT=0.55
ATTENTION_CLS_FUSION_WINDOW_SEC=3.0
```

## 抬头 / 低头判定（避免误判）

优先使用 YOLO 骨架 **pitch**（鼻—肩）与 POCO 数据集语义：

- `pitch < HEAD_PITCH_DOWN_DEG`（默认 11°）→ 抬头看前方 / 正视
- `pitch ≥ HEAD_PITCH_DOWN_DEG` → 低头
- 勿用「脸框 w/h 过小」判低头（旧逻辑会把抬头误判为低头）
- 分类器输出「低头不看黑板」时，若 pitch/骨架不支持低头，会纠正为 `looking_forward`

```env
HEAD_PITCH_CAMERA_BIAS=8.0
HEAD_PITCH_DOWN_DEG=16.0
HEAD_PITCH_UP_DEG=-12.0
HEAD_POSE_HEAD_DOWN_ASPECT_MIN=0.92
HEAD_DOWN_FACE_REL_Y_IN_PERSON=0.72
HEAD_POSE_NOSE_BELOW_SHOULDER_PX=22.0
```

俯视摄像头（笔记本/教室高机位）务必保留 `HEAD_PITCH_CAMERA_BIAS`，否则抬头看屏幕易被算成低头。

## 头部状态字段（不使用眼部状态）

教室摄像头距离远、分辨率有限，无法稳定识别眼睛是否闭合，因此监控输出 `expression_type` 仅表达头部朝向：

- `forward`：抬头 / 正视（非低头）
- `head_down`：低头

评分只看头部朝向（pitch / 骨架 / 脸框几何）、姿态与行为，不再引入睁眼、闭眼、EAR 等眼部判定。历史库中的 `eyes_open` / `eyes_closed` / `eyes_partial` 旧值在读取时统一归并为 `forward`，避免旧数据影响展示。

## 标定流程

1. 录制 5 分钟「教师判定为整体专注」的课堂片段，目标班级均分约 7.0±0.8。
2. 录制明确分心片段（玩手机、趴睡），目标均分 ≤ 4.0。
3. 若高专注占比偏低：略提高 `ATTENTION_ALPHA_ATTENTIVE` 或 `ATTENTION_FUSION_BASE_SCORE`（步长 0.2）。
4. 若低头记笔记仍偏低：提高 `ATTENTION_ALPHA_HEAD_DOWN_WRITING` 或检查数据集「低头」标注口径。
