# 课堂专注度系统优化测试计划

## 1. 测试概述

本测试计划旨在验证课堂专注度智能分析系统优化后的各项功能、性能和安全性改进。

### 1.1 测试目标

1. **功能正确性**: 确保所有优化后的功能正常工作
2. **性能提升**: 验证响应时间减少30%，并发能力提升50%
3. **安全性**: 验证CORS配置、SQL注入防护等安全措施
4. **可维护性**: 验证代码复杂度降低，模块化程度提高
5. **稳定性**: 验证系统在高负载下的稳定性

### 1.2 测试环境

- **开发环境**: Windows 11, Python 3.11, Node.js 20.x
- **数据库**: SQL Server 2019+
- **测试工具**: Postman, Jest, pytest, JMeter

## 2. 安全性测试

### 2.1 CORS策略测试

```bash
# 测试允许的源
curl -H "Origin: http://localhost:3000" -H "Access-Control-Request-Method: POST" -H "Access-Control-Request-Headers: Content-Type" -X OPTIONS --verbose http://localhost:5000/api/health

# 测试不允许的源
curl -H "Origin: http://malicious-site.com" -H "Access-Control-Request-Method: POST" -H "Access-Control-Request-Headers: Content-Type" -X OPTIONS --verbose http://localhost:5000/api/health
```

**预期结果**:
- 允许的源返回 200 和正确的 CORS headers
- 不允许的源返回 403 或缺少 CORS headers

### 2.2 SQL注入防护测试

```bash
# 测试用户输入防护
curl -X POST http://localhost:5000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin\" OR \"1\"=\"1","password":"test"}'

# 测试查询参数防护
curl "http://localhost:5000/api/students?id=1;DROP TABLE Users;"
```

**预期结果**: 所有注入尝试都应被阻止，返回适当的错误信息

### 2.3 认证授权测试

```bash
# 测试无效Token
curl -H "Authorization: Bearer invalid-token" http://localhost:5000/api/protected

# 测试过期Token
curl -H "Authorization: Bearer expired-token" http://localhost:5000/api/protected
```

**预期结果**: 返回 401 Unauthorized

## 3. 功能测试

### 3.1 实时监控功能测试

```javascript
// 测试WebSocket连接
const socket = io('http://localhost:5000', {
  transports: ['websocket'],
  auth: { token: 'valid-jwt-token' }
});

socket.on('connect', () => {
  console.log('WebSocket连接成功');
});

socket.on('face_detection_result', (data) => {
  console.log('收到检测结果:', data);
  // 验证数据结构完整性
  assert(data.faces);
  assert(data.totalFaces >= 0);
  assert(data.avgAttentionScore >= 0);
});
```

**测试步骤**:
1. 启动监控会话
2. 发送测试图像帧
3. 验证检测结果格式
4. 验证学生身份识别准确性
5. 验证专注度评分合理性

### 3.2 人脸识别准确性测试

```python
def test_face_recognition_accuracy():
    """测试人脸识别准确率"""
    service = FaceRecognitionService()

    # 准备测试数据
    known_faces = load_known_faces()
    test_images = load_test_images()

    correct_matches = 0
    total_tests = len(test_images)

    for image_data, expected_id in test_images:
        result = service.recognize_face(image_data, known_faces)
        if result['matched'] and result['student_id'] == expected_id:
            correct_matches += 1

    accuracy = correct_matches / total_tests
    assert accuracy >= 0.85, f"识别准确率过低: {accuracy}"
```

**预期结果**: 准确率 ≥ 85%

### 3.3 数据持久化测试

```python
def test_data_persistence():
    """测试数据写入和读取"""
    # 测试行为数据写入
    behavior_data = {
        'classroom_id': 1,
        'student_id': 1,
        'session_id': 'test-session',
        'attention_score': 8.5,
        'attention_level': 'high'
    }

    # 写入数据
    result = write_behavior_data(behavior_data)
    assert result.success

    # 读取数据
    query_result = query_behavior_data(classroom_id=1, session_id='test-session')
    assert len(query_result) > 0
    assert query_result[0]['attention_score'] == 8.5
```

## 4. 性能测试

### 4.1 响应时间测试

```bash
# 使用ab测试API响应时间
ab -n 1000 -c 50 http://localhost:5000/api/health

# 预期结果: 平均响应时间 < 100ms
```

### 4.2 并发处理测试

```bash
# 使用JMeter测试并发性能
jmeter -n -t concurrent_test.jmx -l results.jtl

# 测试场景:
# - 50个并发用户
# - 持续10分钟
# - 包含API调用和WebSocket连接
```

**预期结果**:
- 并发用户数 ≥ 50
- 错误率 < 1%
- 平均响应时间 < 200ms

### 4.3 内存使用监控

```python
import psutil
import time

def monitor_memory_usage():
    """监控系统内存使用"""
    process = psutil.Process()

    initial_memory = process.memory_info().rss / 1024 / 1024  # MB

    # 模拟高负载操作
    for i in range(1000):
        process_frame_for_monitoring(test_image, students_data)

    peak_memory = process.memory_info().rss / 1024 / 1024  # MB

    memory_increase = peak_memory - initial_memory
    assert memory_increase < 100, f"内存增长过多: {memory_increase}MB"
```

**预期结果**: 内存增长 ≤ 100MB (1000次处理)

## 5. 可维护性