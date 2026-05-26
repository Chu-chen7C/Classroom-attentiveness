# 课堂专注度系统 - 代码审查与优化方案

> 审查日期: 2026-04-16
> 审查范围: commit 7d42d17 → 95b22d3 (108 个文件, +4247/-385 行)

---

## 📊 审查摘要

| 类别 | 关键 | 重要 | 次要 | 合计 |
|------|------|------|------|------|
| 代码复用 | 1 | 3 | 6 | 10 |
| 代码质量 | 4 | 5 | 6 | 15 |
| 效率优化 | 4 | 5 | 6 | 15 |
| **总计** | **9** | **13** | **18** | **40** |

### 总体评分

| 维度 | 评分 | 说明 |
|------|------|------|
| 架构设计 | 7/10 | 良好的分层设计，但缺少抽象层 |
| 代码规范 | 7/10 | 遵循项目规范，但存在不一致 |
| 安全性 | 5/10 | 基本防护到位，但有严重密码安全问题 |
| 性能 | 7/10 | 连接池和优化较好，但查询可优化 |
| 可维护性 | 6/10 | 模块化好，但缺少测试和文档 |
| 可扩展性 | 6/10 | 配置化好，但全局状态限制扩展 |
| **总体** | **6.3/10** | | |

---

## 🚨 关键问题（必须立即修复）

### 1. ✅ 数据库函数重复定义（已修复）
**文件**: `backend/app/database.py`
**问题**: 所有数据库函数被定义两次
**状态**: 已删除重复定义（行 332-432）

### 2. ❌ 不安全的密码哈希（SHA256 → bcrypt）
**文件**: `backend/app/utils/auth.py:9-10`

**当前代码**:
```python
def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode('utf-8')).hexdigest()
```

**修复方案**:
```python
import bcrypt

def hash_password(password: str) -> str:
    """使用 bcrypt 哈希密码"""
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def verify_password(password: str, hashed: str) -> bool:
    """验证密码"""
    return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))
```

**依赖添加** (`requirements.txt`):
```
bcrypt==4.1.2
```

### 3. ❌ SQL 注入风险
**文件**: `backend/app/routes/attention.py:304, 568, 582`

**问题代码**:
```python
rows = execute_query(
    f"""SELECT ... WHERE {where_clause} ...""",
    tuple(params)
)
```

**修复方案 - 白名单验证**:
```python
ALLOWED_CONDITIONS = {
    'student_id': 'student_id = ?',
    'classroom_id': 'classroom_id = ?',
    'start_time': 'start_time >= ?',
    'end_time': 'end_time <= ?',
}

# 构建安全查询
conditions = []
params = []

for key, value in filters.items():
    if key in ALLOWED_CONDITIONS:
        conditions.append(ALLOWED_CONDITIONS[key])
        params.append(value)

where_clause = ' AND '.join(conditions) if conditions else '1=1'

sql = f"""
    SELECT id, student_id, state_type, attention_score, start_time, end_time
    FROM AttentionStateTimeline
    WHERE {where_clause}
    ORDER BY start_time DESC
"""
rows = execute_query(sql, tuple(params))
```

### 4. ❌ 全局会话字典（线程安全与内存泄漏）
**文件**: `backend/app/routes/attention.py:13`

**问题代码**:
```python
_active_sessions: dict = {}
```

**问题**:
- 不支持多 worker 部署
- 服务器重启会话丢失
- 无法实现负载均衡
- 会话只显式停止时删除，导致内存泄漏

**修复方案 - 使用 Redis**:

1. **安装依赖** (`requirements.txt`):
```
redis==5.0.1
```

2. **创建会话管理器** (`backend/app/utils/session_manager.py`):
```python
import redis
import json
import threading
from typing import Optional, Dict, Any
from app.config import Config

class SessionManager:
    def __init__(self):
        self.redis = redis.Redis(
            host='localhost',
            port=6379,
            db=0,
            decode_responses=True
        )
        self.lock = threading.Lock()
        self.session_prefix = 'attention_session:'
        self.session_expiry = 3600  # 1小时过期

    def create_session(self, session_id: str, data: Dict[str, Any]) -> bool:
        """创建新会话"""
        key = f'{self.session_prefix}{session_id}'
        try:
            self.redis.setex(
                key,
                self.session_expiry,
                json.dumps(data)
            )
            return True
        except Exception as e:
            print(f"Redis 错误: {e}")
            return False

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """获取会话数据"""
        key = f'{self.session_prefix}{session_id}'
        try:
            data = self.redis.get(key)
            if data:
                return json.loads(data)
        except Exception as e:
            print(f"Redis 错误: {e}")
        return None

    def update_session(self, session_id: str, data: Dict[str, Any]) -> bool:
        """更新会话数据"""
        return self.create_session(session_id, data)

    def delete_session(self, session_id: str) -> bool:
        """删除会话"""
        key = f'{self.session_prefix}{session_id}'
        try:
            self.redis.delete(key)
            return True
        except Exception as e:
            print(f"Redis 错误: {e}")
            return False

    def list_active_sessions(self) -> list:
        """列出所有活跃会话"""
        try:
            keys = self.redis.keys(f'{self.session_prefix}*')
            return [key.replace(self.session_prefix, '') for key in keys]
        except Exception as e:
            print(f"Redis 错误: {e}")
            return []

# 全局实例
session_manager = SessionManager()
```

3. **更新 attention.py**:
```python
from app.utils.session_manager import session_manager

# 替换所有 _active_sessions 的使用:
# _active_sessions[session_id] = data
# → session_manager.create_session(session_id, data)
```

---

## 📋 重要问题修复计划

### 5. 日期格式化函数重复（5处）

**影响文件**:
- `backend/app/routes/attention.py`
- `backend/app/routes/classroom.py`
- `backend/app/routes/student.py`
- `backend/app/routes/suggestion.py`

（说明：原 `backend/app/routes/quiz.py` 已随答题功能移除，若新建共享日期工具，仅需覆盖上述现存路由文件。）

**修复方案 - 创建共享工具** (`backend/app/utils/datetime.py`):
```python
from datetime import datetime
from typing import Optional

def format_datetime(dt: Optional[datetime], fmt: str = '%Y-%m-%d %H:%M:%S') -> Optional[str]:
    """格式化日期时间为字符串"""
    if dt is None:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt)
        except (ValueError, TypeError):
            return dt
    return dt.strftime(fmt)
```

### 6. 缺少输入验证

**修复方案** (`backend/app/utils/validators.py`):
```python
import re
from functools import wraps
from flask import jsonify

USERNAME_PATTERN = re.compile(r'^[a-zA-Z0-9_\u4e00-\u9fa5]{3,20}$')
PASSWORD_MIN_LENGTH = 8

def validate_username(username: str) -> tuple[bool, str]:
    """验证用户名"""
    if not username:
        return False, '用户名不能为空'
    if not USERNAME_PATTERN.match(username):
        return False, '用户名格式无效（3-20字符，支持中文、字母、数字、下划线）'
    return True, ''

def validate_password(password: str) -> tuple[bool, str]:
    """验证密码强度"""
    if not password:
        return False, '密码不能为空'
    if len(password) < PASSWORD_MIN_LENGTH:
        return False, f'密码长度不能少于{PASSWORD_MIN_LENGTH}位'
    # 可添加更复杂的密码规则
    return True, ''

def validate_request_data(required_fields: dict):
    """请求数据验证装饰器"""
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            from flask import request
            data = request.get_json()

            if not data:
                return jsonify({'error': '请求体不能为空', 'code': 400}), 400

            for field, field_type in required_fields.items():
                if field not in data:
                    return jsonify({'error': f'缺少字段: {field}', 'code': 400}), 400
                if not isinstance(data[field], field_type):
                    return jsonify({
                        'error': f'字段 {field} 类型错误，应为 {field_type.__name__}',
                        'code': 400
                    }), 400

            return f(*args, **kwargs)
        return wrapper
    return decorator
```

### 7. N+1 查询模式优化

**问题位置**: `backend/app/routes/attention.py:424-453`

**当前代码**:
```python
sessions = execute_query(...)  # 1次查询
for s in sessions:
    students_data = execute_query(...)  # N次查询
    timeline_data = execute_query(...)  # N次查询
```

**修复方案 - 使用 JOIN 或批量查询**:
```python
def get_attention_timeline(classroom_id: int, start_time: str, end_time: str) -> dict:
    # 使用 CTE 和 JOIN 一次性获取所有数据
    sql = """
    WITH SessionStudents AS (
        SELECT
            ast.session_id,
            ast.student_id,
            s.name as student_name,
            s.student_number
        FROM AttentionStateTimeline ast
        INNER JOIN Students s ON ast.student_id = s.id
        WHERE ast.classroom_id = ?
          AND ast.start_time >= ?
          AND ast.end_time <= ?
        GROUP BY ast.session_id, ast.student_id, s.name, s.student_number
    ),
    SessionTimeline AS (
        SELECT
            session_id,
            state_type,
            attention_score,
            start_time,
            end_time,
            state_details
        FROM AttentionStateTimeline
        WHERE classroom_id = ?
          AND start_time >= ?
          AND end_time <= ?
        ORDER BY session_id, start_time
    )
    SELECT
        st.session_id,
        MIN(st.start_time) as session_start,
        MAX(st.end_time) as session_end,
        JSON_ARRAYAGG(
            JSON_OBJECT(
                'state_type', st.state_type,
                'attention_score', st.attention_score,
                'start_time', st.start_time,
                'end_time', st.end_time,
                'state_details', st.state_details
            )
        ) as timeline
    FROM SessionTimeline st
    GROUP BY st.session_id
    """
    params = (classroom_id, start_time, end_time, classroom_id, start_time, end_time)
    return execute_query(sql, params)
```

### 8. 字符串类型的专注度等级

**修复方案** (`backend/app/services/attention_service.py`):
```python
from enum import Enum
from typing import Literal

class AttentionLevel(str, Enum):
    HIGH = 'high'
    MEDIUM = 'medium'
    LOW = 'low'

    @classmethod
    def from_score(cls, score: float) -> 'AttentionLevel':
        if score >= Config.HIGH_ATTENTION_MIN:
            return cls.HIGH
        elif score >= Config.MEDIUM_ATTENTION_MIN:
            return cls.MEDIUM
        return cls.LOW

# 使用示例
level = AttentionLevel.from_score(8.5)  # AttentionLevel.HIGH
if level == AttentionLevel.HIGH:
    print("高专注度")
```

---

## ⚡ 效率优化方案

### 9. 无界内存增长修复

**问题位置**: `backend/app/services/face_recognition_service.py:108-111`

**修复方案**:
```python
import collections

class FaceRecognitionService:
    def __init__(self):
        # 使用固定大小的双端队列实现滑动窗口
        self._classroom_stats_window = {
            'samples': collections.deque(maxlen=100),  # 最多保留100个样本
            'last_cleanup': time.time()
        }
        self._cleanup_interval = 300  # 5分钟清理一次

    def add_sample(self, sample: dict):
        """添加样本，自动限制大小"""
        self._classroom_stats_window['samples'].append(sample)

        # 定期清理过期样本
        now = time.time()
        if now - self._classroom_stats_window['last_cleanup'] > self._cleanup_interval:
            self._cleanup_old_samples(now)
            self._classroom_stats_window['last_cleanup'] = now

    def _cleanup_old_samples(self, current_time: float):
        """清理超过时间窗口的样本"""
        max_age = Config.VISION_CLASSROOM_STATS_WINDOW_SEC
        while self._classroom_stats_window['samples']:
            if current_time - self._classroom_stats_window['samples'][0]['timestamp'] > max_age:
                self._classroom_stats_window['samples'].popleft()
            else:
                break
```

### 10. 模型文件重复复制优化

**问题位置**: `backend/app/services/face_recognition_service.py:261-334`

**修复方案**:
```python
import os
import hashlib

def _init_cascades(self):
    """初始化 Haar 级联分类器"""
    cascade_path = Config.FACE_CASCADE_PATH
    temp_dir = tempfile.gettempdir()

    # 计算源文件哈希
    with open(cascade_path, 'rb') as f:
        source_hash = hashlib.md5(f.read()).hexdigest()

    # 检查是否已存在且有效
    temp_cascade = os.path.join(temp_dir, 'haarcascade_frontalface_default.xml')
    if os.path.exists(temp_cascade):
        with open(temp_cascade, 'rb') as f:
            temp_hash = hashlib.md5(f.read()).hexdigest()
        if temp_hash == source_hash:
            self.face_cascade = cv2.CascadeClassifier(temp_cascade)
            if not self.face_cascade.empty():
                return  # 已有有效文件，跳过复制

    # 只在必要时复制
    shutil.copy2(cascade_path, temp_cascade)
    self.face_cascade = cv2.CascadeClassifier(temp_cascade)
```

### 11. 前端状态更新优化

**问题位置**: `frontend/src/pages/teacher/RealtimeMonitor.tsx`

**修复方案 - 变更检测**:
```typescript
// 使用 useMemo 和 shallow compare 避免不必要的更新
const updateRealtimeData = useCallback((newData: RealtimeDataType) => {
  setPrevData((prev) => {
    // 浅比较，只有值真正变化时才更新
    if (shallowEqual(prev, newData)) {
      return prev; // 返回相同引用，避免重新渲染
    }
    return newData;
  });
}, []);

// 或使用 useCallback + 深度比较
const updateWithComparison = useCallback((key: string, newValue: any) => {
  setData((prev) => {
    if (JSON.stringify(prev[key]) === JSON.stringify(newValue)) {
      return prev; // 值未变化
    }
    return { ...prev, [key]: newValue };
  });
}, []);
```

---

## 📦 依赖更新清单

### 需要添加的依赖
```
# requirements.txt
bcrypt==4.1.2          # 安全密码哈希
redis==5.0.1           # 会话存储
pydantic==2.9.2        # 数据验证（已存在，但需充分使用）
```

### 需要更新的依赖
```
# 检查是否有安全更新
pip-audit
```

---

## 🗓️ 修复优先级时间表

### 第 1 天（紧急修复）
- [x] 删除重复数据库函数
- [ ] 修复密码哈希为 bcrypt
- [ ] 修复 SQL 注入风险
- [ ] 检查 .env 文件安全性

### 第 2-3 天（重要修复）
- [ ] 实现 Redis 会话管理
- [ ] 创建共享日期格式化工具
- [ ] 添加输入验证装饰器
- [ ] 修复 N+1 查询模式

### 第 1 周（质量改进）
- [ ] 使用枚举替代字符串类型
- [ ] 统一错误处理模式
- [ ] 添加配置验证
- [ ] 修复无界内存增长问题

### 第 2 周（效率优化）
- [ ] 优化模型文件加载
- [ ] 实现前端变更检测
- [ ] 优化数据库连接池
- [ ] 添加性能监控

### 第 3-4 周（长期改进）
- [ ] 添加单元测试（目标覆盖率 >70%）
- [ ] 实现 Repository 模式
- [ ] 完善 API 文档
- [ ] 添加集成测试

---

## 🎯 成功标准

修复完成后应满足：

1. **安全性**: 所有已知安全漏洞已修复
2. **性能**: 无 N+1 查询，内存使用受控
3. **可维护性**: 代码重复率 <5%
4. **测试**: 核心功能有测试覆盖
5. **文档**: API 文档完整

---

## 📝 检查清单

修复完成后验证：

- [ ] 所有数据库查询已参数化
- [ ] 密码使用 bcrypt 哈希
- [ ] 会话使用 Redis 存储
- [ ] 无重复函数定义
- [ ] 日期格式化使用共享工具
- [ ] 所有 API 端点有输入验证
- [ ] 无 N+1 查询模式
- [ ] 内存使用有明确上限
- [ ] 前端状态更新有变更检测
- [ ] 错误处理统一格式
