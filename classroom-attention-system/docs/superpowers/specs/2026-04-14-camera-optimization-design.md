# 摄像头优化与人脸录入简化设计方案

## 1. 项目背景

当前课堂专注度监控系统存在两个主要问题：
1. **摄像头监控功能**：FPS显示始终为0，无法准确反映系统性能
2. **人脸录入模块**：流程过于复杂，动作检测不灵敏，用户体验差

## 2. 问题分析

### 2.1 FPS显示问题
**根本原因：**
- 帧计数器初始化时机不当
- `lastTickAtRef` 和 `frameCountRef` 的更新与视频帧捕获不同步
- FPS计算逻辑在视频就绪前就被调用

**影响：**
- 无法监控系统性能
- 用户无法判断监控流畅度
- 可能隐藏其他性能问题

### 2.2 人脸录入问题
**当前流程的复杂性：**
- 5个动作要求：正视、眨眼、张嘴、左转、右转
- 需要采集4-6张样本照片
- 依赖姿态识别，动作检测不灵敏
- 流程3步，1000+行代码

**失败原因：**
- LBP特征对光照和角度敏感
- 质量校准参数过于严格
- 动作识别算法准确率低

## 3. 解决方案

### 3.1 FPS显示修复方案

#### 3.1.1 初始化时机修复
**文件：** `frontend/src/pages/teacher/CameraMonitor.tsx`
**修改位置：** `startMonitoring` 函数

```typescript
// 修复前的问题：在视频未就绪时就初始化FPS
frameCountRef.current = 0
lastTickAtRef.current = performance.now()
fpsEmaRef.current = 0

// 修复方案：在视频真正开始播放后再初始化
const video = videoRef.current
if (video.readyState >= 3) {
  initializeFPS()
} else {
  video.addEventListener('canplay', initializeFPS, { once: true })
}

const initializeFPS = () => {
  frameCountRef.current = 0
  lastTickAtRef.current = performance.now()
  fpsEmaRef.current = 0
  fpsTimerRef.current = requestAnimationFrame(updateFPS)
}
```

#### 3.1.2 帧同步优化
```typescript
// 使用requestAnimationFrame与视频帧同步
const updateVideoFPS = () => {
  if (!isMonitoringRef.current || video.paused || video.ended) {
    return
  }

  frameCountRef.current++
  requestAnimationFrame(updateVideoFPS)
}

// 确保FPS计算间隔正确
const updateFPS = () => {
  if (!isMonitoringRef.current) return

  const now = performance.now()
  const elapsed = now - (lastTickAtRef.current || now)

  // 仅在时间间隔合理时计算FPS
  if (elapsed > 100) {
    const instantFPS = elapsed > 0 ? (frameCountRef.current / (elapsed / 1000)) : 0
    // ... EMA计算 ...
  }

  // 重置计数器
  frameCountRef.current = 0
  lastTickAtRef.current = now
}
```

#### 3.1.3 调试信息增强
```typescript
// 添加FPS调试日志
console.log('[CameraMonitor] FPS初始化 - 帧数:', frameCountRef.current,
             '时间戳:', lastTickAtRef.current,
             'EMA:', fpsEmaRef.current)

// 在界面上显示更详细的FPS信息
<div>
  <Tag color="blue">{fps} FPS</Tag>
  {fps > 0 && (
    <Tag color={fps >= 15 ? 'green' : fps >= 10 ? 'orange' : 'red'}>
      {fps >= 15 ? '流畅' : fps >= 10 ? '正常' : '卡顿'}
    </Tag>
  )}
  {/* 新增：FPS详情 */}
  <Tooltip title={`当前帧数: ${frameCountRef.current}, 上次更新: ${lastTickAtRef.current ? (Date.now() - lastTickAtRef.current) + 'ms' : '从未'}`}>
    <Tag color="purple">调试</Tag>
  </Tooltip>
</div>
```

### 3.2 人脸录入简化方案

#### 3.2.1 流程简化
**目标：** 从3步流程简化为2步

**原流程：**
1. 选择学生
2. 拍摄人脸（完成5个动作）
3. 确认保存

**新流程：**
1. 选择学生 → 2. 开始录入 → 3. 自动拍照并保存

#### 3.2.2 前端简化实现
**文件：** `frontend/src/pages/teacher/FaceRegister.tsx`

**移除内容：**
- ❌ 所有动作检测逻辑（5个动作）
- ❌ 动作进度条和状态显示
- ❌ `actionDone` 状态管理
- ❌ 复杂的状态判断逻辑

**新增内容：**
```typescript
// 简化的录入流程
const handleStartCapture = async () => {
  if (!selectedStudent) {
    message.warning('请先选择学生');
    return;
  }

  setIsCapturing(true);
  setCapturedSamples([]);
  setDetectStatus('正在启动摄像头...');

  // 启动摄像头
  const ok = await startCamera();
  if (!ok) {
    setIsCapturing(false);
    return;
  }

  // 检测人脸后自动拍照
  setDetectStatus('检测人脸中...');

  // 设置定时器自动拍照
  let photoCount = 0;
  const maxPhotos = 4;

  const photoTimer = setInterval(() => {
    capturePhotoAndAnalyze();
    photoCount++;

    if (photoCount >= maxPhotos) {
      clearInterval(photoTimer);
      setTimeout(() => {
        stopCamera();
        setIsCapturing(false);
        setCurrentStep(2);
        setDetectStatus(`已采集${maxPhotos}张人脸照片`);
      }, 1000);
    }
  }, 1000);
}

// 简化的人脸检测和拍照
const capturePhotoAndAnalyze = () => {
  const photo = captureFrame();
  if (photo) {
    // 发送检测请求
    fetch(`${API_BASE}/api/face/monitoring/analyze`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ image: photo }),
    })
    .then(res => res.json())
    .then(result => {
      if (result.totalFaces > 0) {
        addCaptureSample(photo);
        setDetectStatus(`已采集${capturedSamples.length + 1}张有效照片`);
      }
    });
  }
}
```

#### 3.2.3 界面简化

**修改：**
- 移除动作提示区域
- 简化为单一进度条显示采样进度
- 添加"重新拍照"和"确认保存"按钮

```jsx
{currentStep === 1 && (
  <div>
    {/* 简化的摄像头区域 */}
    <div style={{ position: 'relative', width: '100%', height: 400 }}>
      <video ref={videoRef} style={{ width: '100%', height: '100%' }} />
      <div style={{ position: 'absolute', top: 10, left: 10 }}>
        {isCapturing && <Tag color="blue">正在采集照片...</Tag>}
      </div>
    </div>

    {/* 简化的进度条 */}
    <div style={{ textAlign: 'center', marginTop: 16 }}>
      <Progress
        percent={Math.round((capturedSamples.length / 4) * 100)}
        status="active"
      />
      <Text>已采集 {capturedSamples.length}/4 张有效照片</Text>
    </div>

    {/* 简化的按钮 */}
    <div style={{ textAlign: 'center', marginTop: 16 }}>
      <Button onClick={() => capturePhotoAndAnalyze()} disabled={capturedSamples.length >= 4}>
        立即拍照
      </Button>
      <Button onClick={stopCapture} danger style={{ marginLeft: 8 }}>
        停止
      </Button>
    </div>
  </div>
)}
```

### 3.3 后端特征优化方案

#### 3.3.1 质量参数放宽
**文件：** `backend/app/services/face_service.py`
**修改位置：** `_calibration` 字典和 `_evaluate_face_roi_quality` 函数

```python
# 放宽质量校准参数
_calibration = {
    'min_face_blur': 45.0,        # 从65.0降低到45.0
    'min_face_area_ratio': 0.0025, # 从0.0045降低到0.0025
    'min_match_confidence': 0.04, # 从0.06降低到0.04
    # 其他参数保持不变...
}

def _evaluate_face_roi_quality(face_gray, image_shape, face_bbox):
    # ... 现有代码 ...

    # 调整评分逻辑
    blur_val = float(cv2.Laplacian(face_gray, cv2.CV_64F).var())
    mean_light = float(np.mean(face_gray))
    area_ratio = float((w * h) / max(1.0, ih * iw))

    # 更宽松的质量评分
    blur_score = min(1.0, blur_val / 120.0)  # 调整分母
    light_score = max(0.0, 1.0 - abs(mean_light - 120.0) / 120.0)  # 调整范围
    area_score = min(1.0, area_ratio / 0.015)  # 调整阈值

    # 调整权重
    quality = 0.4 * blur_score + 0.2 * light_score + 0.4 * area_score
    ok = blur_val >= 40.0 and area_ratio >= 0.002 and (30.0 <= mean_light <= 240.0)  # 放宽条件

    return {'ok': ok, 'score': round(float(quality), 4), 'reason': reason}
```

#### 3.3.2 LBP特征增强
```python
def _compute_lbp(gray_img):
    h, w = gray_img.shape
    lbp = np.zeros_like(gray_img, dtype=np.uint8)

    # 添加预处理：提高对比度
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray_img)

    # LBP计算...
    # 现有代码保持不变，但基于enhanced图像计算

    # 特征后处理：添加归一化
    lbp_normalized = cv2.normalize(lbp, None, 0, 255, cv2.NORM_MINMAX)
    return lbp_normalized
```

#### 3.3.3 错误信息增强
```python
def extract_face_features(image_data: str) -> list:
    # ... 现有代码 ...

    # 更详细的错误信息
    if len(faces) == 0:
        # 分析失败原因
        h, w = image.shape[:2]
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        # 检查是否存在皮肤色区域
        skin_mask = detect_skin_regions(gray)
        skin_pixels = cv2.countNonZero(skin_mask)

        error_msg = f'未检测到人脸. 图像尺寸: {w}x{h}, 皮肤区域像素: {skin_pixels}'
        if skin_pixels < w * h * 0.05:  # 皮肤区域太少
            error_msg += '. 可能是光线不足或摄像头角度问题'
        elif h < 300 or w < 300:  # 图像太小
            error_msg += '. 建议靠近摄像头，确保脸部占画面1/3以上'

        logger.error(error_msg)
        return None

    # ... 现有代码 ...
```

## 4. 实施计划

### 4.1 第一阶段：FPS修复（1-2天）
1. 修改 `CameraMonitor.tsx` 中的FPS计算逻辑
2. 添加调试日志
3. 测试FPS显示是否正常
4. 验证帧率准确性

### 4.2 第二阶段：人脸录入简化（2-3天）
1. 修改 `FaceRegister.tsx`，移除动作检测
2. 实现自动拍照逻辑
3. 简化UI界面
4. 测试简化后的流程

### 4.3 第三阶段：后端优化（1-2天）
1. 调整人脸质量检测参数
2. 增强LBP特征提取
3. 添加详细错误信息
4. 测试识别准确率

### 4.4 第四阶段：整体测试（1天）
1. 完整测试FPS功能
2. 测试简化后的人脸录入
3. 验证识别准确率
4. 性能对比测试

## 5. 验收标准

### 5.1 FPS修复验收
- ✅ 启动监控后FPS显示正常（5-30之间）
- ✅ FPS数值随视频实际流畅度变化
- ✅ 无FPS显示异常（如持续0或NaN）
- ✅ 不同检测间隔下FPS正确计算

### 5.2 人脸录入验收
- ✅ 录入流程不超过2步
- ✅ 用户只需对准摄像头，无需特定动作
- ✅ 能成功录入人脸特征
- ✅ 录入后的学生能在监控中被识别
- ✅ 错误提示清晰易懂

### 5.3 整体体验验收
- ✅ 用户操作步骤减少60%以上
- ✅ 人脸录入成功率提升至90%以上
- ✅ 监控界面性能指标准确显示
- ✅ 系统响应速度无明显下降

## 6. 风险与应对

### 6.1 技术风险
- **风险**：简化动作检测可能导致识别准确率下降
- **应对**：通过增加样本数量和放宽质量参数补偿

- **风险**：FPS计算仍然不准确
- **应对**：添加多种FPS计算方法，互相验证

### 6.2 用户接受风险
- **风险**：用户习惯简化前的复杂流程
- **应对**：提供详细的操作指南，强调便利性

## 7. 后续优化建议

1. **性能监控**：添加FPS历史记录和趋势分析
2. **批量录入**：支持多人同时录入人脸
3. **自动推荐**：根据环境光照自动调整摄像头参数
4. **AI辅助**：使用深度学习提高人脸检测准确率

---

*设计文档创建时间：2026-04-14*
*设计者：Claude Code*