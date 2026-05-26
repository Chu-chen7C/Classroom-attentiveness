# 录入链路一致化设计（方案 A：仅保存特征）

## 1. 目标与范围

把“人脸录入(enroll)”链路做成稳定、可控、低耗时、立即生效的一致闭环：

- **坐标与数据契约统一**：检测框/绘制/裁剪统一使用 **归一化坐标(0-1)**。
- **前端先裁 ROI 再上传**：用检测框把采集图裁成人脸 ROI 上传，降低后端耗时。
- **质量门禁可控**：后端录入强制校验 **仅 1 张人脸且质量达标**（模糊/亮度/面积阈值），避免录错人。
- **缓存策略及时生效**：录入/删除成功后主动失效班级学生特征缓存，让监控立即使用新特征。
- **安全与最小化**：`/face/detect` 加鉴权与限流；录入接口不回传特征片段；弃用 `face_image_path`（统一 NULL）。

非目标：
- 不做特征算法大换血（仍复用现有特征提取/模板融合能力）。
- 不在本次做 DB schema 迁移（`face_image_path` 字段保留但弃用）。

## 2. 核心契约（Contracts）

### 2.1 后端 `POST /api/face/detect` 响应契约（统一归一化）

**请求**：

- JSON: `{ image: "<dataUrl | base64>" }`
- 必须携带鉴权（见 §6）。

**响应**（示例）：

```json
{
  "normalized": true,
  "imageWidth": 320,
  "imageHeight": 180,
  "faces": [
    { "x": 0.32, "y": 0.18, "width": 0.28, "height": 0.38, "confidence": 0.87 }
  ],
  "count": 1
}
```

约束：
- `faces[*].x/y/width/height` 全部在 \([0,1]\)。
- `imageWidth/imageHeight` 是“后端检测所用图片”的尺寸，仅用于调试与一致性校验。

兼容性：
- 若后端检测模块内部输出像素坐标，必须在路由层统一归一化后返回。

### 2.2 前端绘制与裁剪契约

前端内部只保留一种 bbox 表达：`NormalizedBBox = { x,y,width,height }`（0-1，相对“视频帧内容”）。

**绘制 overlay（video objectFit=contain）**：
- 通过 `video.clientWidth/Height` 与 `video.videoWidth/Height` 计算内容区缩放与 letterbox 偏移：
  - `scale = min(displayW/vw, displayH/vh)`
  - `contentW = vw*scale, contentH = vh*scale`
  - `offsetX = (displayW-contentW)/2, offsetY = (displayH-contentH)/2`
- 将归一化 bbox 映射到显示坐标：
  - `rx = offsetX + x*contentW`
  - `ry = offsetY + y*contentH`
  - `rw = width*contentW`
  - `rh = height*contentH`
- 镜像：video 若使用 `transform: scaleX(-1)`，overlay 不镜像，则绘制时对 `x` 做镜像换算（仅在内容区内镜像）。

**裁剪人脸 ROI 并上传**：
- 在采集时，基于 `video.videoWidth/Height` 将归一化 bbox 转为像素框，并可加 padding（例如 15%-25%）：
  - `px = x*vw`, `py = y*vh`, `pw = width*vw`, `ph = height*vh`
- 用隐藏 canvas 从 video 帧裁出 ROI，**将 ROI 统一缩放到较小边长**（建议 224~320），再编码 JPEG 上传。
- 上传 payload 改为 `images: [roiDataUrl, ...]`（多样本），禁止再上传整帧（除非降级兜底）。

## 3. 录入接口与质量门禁（Backend Enrollment Gate）

### 3.1 `POST /api/students/face/register` 行为

输入：支持 `image` 或 `images[]`（Base64/DataURL），由前端上传 ROI。

强制门禁：
- **仅 1 张人脸**：
  - 对每张输入图像/ROI 做人脸检测，若 `count != 1`，该样本拒绝并记录原因：
    - `no_face` / `multi_face`
- **质量达标**（至少包含）：
  - **模糊**：Laplacian 方差 >= `ENROLL_MIN_BLUR`
  - **亮度**：灰度均值在 `[ENROLL_MIN_LIGHT, ENROLL_MAX_LIGHT]`
  - **面积**：人脸 bbox 面积占图像面积 >= `ENROLL_MIN_FACE_AREA_RATIO`

聚合策略：
- 仅对通过门禁的样本提取特征并参与模板融合。
- 若有效样本数为 0：返回 400，并给出可读错误与少量 `rejectedDetails`（最多 5 条）。

输出：
- 不返回任何特征向量片段（例如 `features[:10]` 必须移除）。
- 返回统计信息：`sampleCount`, `rejectedSamples`, `expandedImageCount` 等。

### 3.2 建议的错误码/字段（便于前端提示）

HTTP 400：
- `no_valid_sample`: 全部样本被门禁拒绝
- `student_not_found`
- `invalid_payload`

JSON（示例）：

```json
{
  "error": "未检测到有效人脸：请确保仅一人入镜且面部清晰",
  "code": 400,
  "rejectedCount": 12,
  "rejectedDetails": [
    { "index": 0, "reason": "multi_face" },
    { "index": 1, "reason": "blur_too_low: 41.2 < 60.0" }
  ]
}
```

## 4. 缓存立即生效策略（Invalidate-on-Write）

现状：`backend/app/routes/face.py` 中 `_students_cache` 以 classroom_id 缓存 30s。

改造要求：
- 提供一个可调用的失效函数：`invalidate_students_cache(classroom_id: int | None)`
  - `None` 表示全量失效（保守兜底）
  - 指定班级则只清该 key
- 在以下写操作成功后主动调用：
  - `POST /api/students/face/register`：根据学生的 `classroom_id` 失效该班缓存
  - `POST /api/students/face/delete`：同上

验收：
- 录入/删除后，无需等待 TTL，监控下一次 analyze 立刻能识别新特征/不再识别已删特征。

## 5. 数据库字段策略（方案 A）

- `Students.face_features`：唯一权威产物（必须正确保存）。
- `Students.face_image_path`：**弃用**。
  - 录入成功：统一写 `NULL`（避免“假路径”）。
  - 删除人脸：保持 `NULL`。

备注：本次不做 DB schema 迁移；如未来需要审计可再引入独立表或对象存储策略。

## 6. 安全：鉴权与限流

### 6.1 `/api/face/detect` 鉴权

- 需要 `token_required`（至少登录态），建议进一步要求 `teacher_required`（取决于业务是否允许学生端调用 detect）。

### 6.2 `/api/face/detect` 限流（轻量内存桶）

目标：避免被刷导致后端 CPU 飙升。

- Key：优先 token 用户 id；无 token 则退化为 IP。
- 策略建议：`10 req / 10 sec / key`，超出返回 429。

## 7. 观测与调试

- 所有门禁拒绝原因需要可追踪（日志 + `rejectedDetails` 截断返回）。
- detect 响应必须包含 `normalized=true` 与 `imageWidth/Height`，便于定位“坐标系不一致”。

## 8. 验收标准

- **坐标一致**：在不同窗口大小/缩放/分辨率下，绿框稳定贴合人脸；裁剪后的 ROI 与绿框区域一致。
- **性能下降**：录入时单次请求体积显著降低（ROI），后端处理时间下降（可通过日志对比）。
- **门禁有效**：多人入镜/模糊/过暗/脸太小会被拒绝，并给出清晰提示。
- **立即生效**：录入/删除后监控不需要等 TTL。
- **安全**：detect 必须鉴权；超过限流阈值返回 429；录入响应不再包含特征片段。

---

*设计文档创建时间：2026-04-27*
