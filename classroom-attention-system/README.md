# 课堂专注度智能分析系统

基于人脸识别和姿态检测的课堂学生专注度实时分析系统。

## 项目仓库

- Gitee：https://gitee.com/tianyou_y/Classroom-attentiveness-zhuanzhibei

## 项目简介

本系统通过摄像头实时捕捉课堂画面，利用 AI 人脸识别和姿态检测技术，分析每位学生的专注度状态（高/中/低），并提供详细的数据统计和报表功能。

### 核心功能

- **实时人脸检测与识别**：快速检测课堂中学生的人脸，并匹配学生身份
- **专注度分析**：基于头部姿态、眼神、表情等多维度分析学生专注度
- **行为检测**：检测趴桌、举手、写字、转头等课堂行为
- **实时监控面板**：教师可实时查看全班学生的专注度状态
- **历史数据分析**：查看课堂专注度历史趋势和详细报表
- **学生门户**：学生账号登录后可查看说明页（专注度监控与分析在教师端完成）

## 技术栈

### 后端
- **框架**：Flask（实时能力为 HTTP 轮询 + MJPEG 流；Flask-SocketIO 依赖存在但未注册事件）
- **数据库**：SQL Server
- **AI 模型**：YOLO11n-pose（人体+姿态）+ YuNet/SFace（人脸）+ YOLO11n-cls（专注分类，自训练）
- **语言**：Python 3.8+

### 前端
- **框架**：React 18 + TypeScript
- **UI 库**：Ant Design 5
- **构建工具**：Vite
- **图表**：Recharts

## 项目结构

```
classroom-attention-system/
├── backend/                      # 后端服务
│   ├── app/                      # 应用核心代码
│   │   ├── models/               # 数据模型
│   │   ├── routes/               # API 路由
│   │   ├── services/             # 业务逻辑服务
│   │   ├── utils/                # 工具函数
│   │   ├── vision/               # 视觉算法
│   │   ├── config.py             # 配置文件
│   │   ├── database.py           # 数据库连接
│   │   └── sql_server.py         # SQL Server 操作
│   ├── migrations/               # 数据库迁移脚本
│   ├── models/                   # AI 模型文件（YOLO）
│   ├── scripts/                  # 辅助脚本
│   ├── requirements.txt         # Python 依赖
│   ├── run.py                    # 启动脚本
│   └── schema.sql               # 数据库表结构
│
└── frontend/                    # 前端应用
    ├── src/
    │   ├── components/          # 公共组件
    │   ├── layouts/             # 页面布局
    │   ├── pages/               # 页面组件
    │   │   ├── teacher/         # 教师端页面
    │   │   └── student/         # 学生端页面
    │   ├── services/            # API 服务
    │   └── types/               # TypeScript 类型定义
    ├── package.json
    └── vite.config.ts
```

## 快速开始

### 环境要求

- Python 3.8+
- Node.js 16+
- SQL Server 2019+
- Windows 10/11（推荐）

### 1. 克隆项目

```bash
git clone https://gitee.com/tianyou_y/Classroom-attentiveness-zhuanzhibei.git
cd Classroom-attentiveness-zhuanzhibei/classroom-attention-system
```

### 2. 后端设置

#### 创建 Python 虚拟环境

```bash
cd backend
python -m venv venv

# Windows 激活
venv\Scripts\activate

# Linux/Mac
source venv/bin/activate
```

#### 安装依赖

```bash
pip install -r requirements.txt
```

#### 配置数据库

创建 `.env` 文件或设置环境变量：

```env
DB_SERVER=localhost
DB_NAME=ClassroomAttention
DB_USER=your_username
DB_PASSWORD=your_password
FLASK_ENV=development
FLASK_HOST=127.0.0.1
FLASK_PORT=5000
SECRET_KEY=your-secret-key-here
INIT_DB=true
```

#### 初始化数据库

```bash
python init_db.py
```

当前版本的建表脚本**不再创建**已废弃的答题表（`Quizzes`、`StudentAnswers`）。若你的数据库是**旧版本升级**而来且仍存在这两张表，可在**备份后**在 SQL Server 中执行：

`backend/scripts/drop_quiz_tables.sql`

执行顺序已在脚本内写明（先删 `StudentAnswers`，再删 `Quizzes`）。

#### 启动后端服务

```bash
python run.py
```

后端服务将在 `http://127.0.0.1:5000` 启动。

### 3. 前端设置

#### 安装依赖

```bash
cd frontend
npm install
```

#### 启动开发服务器

```bash
npm run dev
```

前端应用将在 `http://localhost:3000` 启动。

### 4. 访问系统

1. 打开浏览器访问 `http://localhost:5188`
2. 使用系统管理员账号登录（登录页选择「系统管理员」标签，默认 `admin / 123456`）
3. 进入"摄像头监控"页面开始使用

## 生产部署

完整步骤见 [`deploy/DEPLOYMENT.md`](deploy/DEPLOYMENT.md)，包含：

- 三种架构（云端全栈 / 云端 + 校园 VPN / 校内全栈 + 云端 frp）
- Windows Server 服务器规格、大陆域名备案、HTTPS
- SQL Server 账号认证（`DB_USER` / `DB_PASSWORD`）与迁移顺序
- Nginx 配置、Windows 服务（NSSM）、每日自动备份
- 老师电脑摄像头与教室 RTSP 摄像头两种接入方式
- 上线检查清单与常见问题

配套文件：

- [`deploy/env.production.example`](deploy/env.production.example)：生产 `.env` 模板
- [`deploy/nginx.conf`](deploy/nginx.conf)：HTTPS + 反向代理 + MJPEG 流配置
- [`deploy/install-service.ps1`](deploy/install-service.ps1)：注册后端 Windows 服务
- [`deploy/backup-task.ps1`](deploy/backup-task.ps1)：每日备份计划任务
- [`deploy/CLOUD-SETUP-ALIYUN.md`](deploy/CLOUD-SETUP-ALIYUN.md)：云服务器采购/安全组/备案清单（含腾讯云对照）
- [`deploy/frp/README.md`](deploy/frp/README.md)：校内主机 + ¥68 云端入口（frp）多老师部署方案

## 配置说明

### 后端配置 (backend/.env)

| 配置项 | 说明 | 默认值 |
|--------|------|--------|
| DB_SERVER | SQL Server 服务器地址 | localhost |
| DB_NAME | 数据库名称 | ClassroomAttention |
| DB_USER | 数据库用户名 | - |
| DB_PASSWORD | 数据库密码 | - |
| FLASK_ENV | Flask 运行环境 | development |
| FLASK_HOST | 后端监听地址 | 127.0.0.1 |
| FLASK_PORT | 后端监听端口 | 5000 |
| SECRET_KEY | JWT 密钥 | - |
| INIT_DB | 启动时初始化数据库 | false |

### 前端配置

前端默认请求**同源** `/api`（开发时由 Vite 代理到 `127.0.0.1:5000`），因此同机或反向代理部署无需任何配置。

仅当前后端**跨域分机部署**时，才需要在构建前设置 `VITE_API_URL`（末尾不要带斜杠）：

```bash
# 例：后端在 192.168.1.10:5000
set VITE_API_URL=http://192.168.1.10:5000
npm run build
```

未设置时不会回退到 `localhost`，避免把请求打到访问者自己的机器上。

### AI 模型配置

监控与训练统一使用 **YOLO11n**（Ultralytics）：

| 文件 | 用途 |
|------|------|
| `yolo11n-pose.pt` | 实时监控：人体框 + 17 关键点 |
| `yolo11n-cls.pt` | 专注四分类训练基座 |
| `yolo11n.pt` | 课堂行为 8 类检测训练基座 |
| `face_detection_yunet_2023mar.onnx` | 人脸检测 |
| `face_recognition_sface_2021dec.onnx` | 人脸识别 |
| `attention_cls_best.pt` | **自训练**专注四分类权重（固定交付版，v6） |
| `behavior_det_best.pt` | **自训练**课堂行为 8 类检测权重（固定交付版，v4） |

> 前五项可由 `scripts/download_models.py` 下载；后两项为自训练权重，随仓库/交付包直接提供，无需下载。
> 代码优先加载这两个固定文件，找不到时才回退到 `runs/**/best.pt`（按修改时间取最新，不保证最优）。

```bash
cd backend
python scripts/download_models.py          # YuNet + SFace
python scripts/download_models.py --yolo11 # 可选：预下载 YOLO11n 到 models/
```

首次监控运行时 Ultralytics 也会自动下载缺失的 `.pt` 权重。

## API 文档

### 认证接口

- `POST /api/auth/register` - 用户注册
- `POST /api/auth/login` - 用户登录
- `GET /api/auth/me` - 获取当前用户信息

### 班级管理

- `GET /api/classrooms` - 获取班级列表
- `POST /api/classrooms` - 创建班级
- `GET /api/classrooms/:id` - 获取班级详情

### 课表

- `GET /api/schedules` - 获取当前教师课表（可选 `?classroomId=` 过滤）
- `POST /api/schedules` - 新增课程（课名、班级、星期、起止节次、生效起止日期、上课老师、地点）
- `PUT /api/schedules/:id` - 修改课程
- `DELETE /api/schedules/:id` - 删除课程
- `GET /api/schedules/:id/data?date=YYYY-MM-DD` - 该课程在指定日期、指定节次窗口内的**逐学生**专注度（含未采集学生、高/中/低分布、主要状态）
- `GET /api/schedules/:id/students/:studentId?date=YYYY-MM-DD` - 单个学生在该时间窗内的专注画像（1 分钟曲线、状态带、走神时段、稳定性、班级对比、近 5 周趋势、解读建议）
- `GET /api/schedules/:id/report?date=YYYY-MM-DD` - 导出该次课的课后报告（xlsx：课程概览、学生专注明细、课堂互动）
- `GET /api/schedules/:id/quality?date=YYYY-MM-DD` - 数据可靠性：识别覆盖率、学生覆盖分布、画面区域差异、置信度与提示
- `GET /api/schedules/:id/engagement?date=YYYY-MM-DD` - 专注 × 互动关联：参与/未参与学生的平均专注度、相关系数与结论

### 课堂互动

- `GET /api/interactions` - 互动列表（含题目数、参与人数、累计互动分；可选 `?scheduleId=` 按课表课程过滤）
- `POST /api/interactions` - 创建互动（关联课表课程 + 题目数组，题目含题型/题干/选项/答案/分值/权重）
- `GET /api/interactions/:id` - 互动详情（题目、班级学生名单与得分、最近作答）
- `DELETE /api/interactions/:id` - 删除互动
- `POST /api/interactions/:id/responses` - 记录一次作答（`isCorrect` 决定是否得分，得分 = 分值 × 权重）
- `GET /api/interactions/students/:studentId` - 学生的互动历史与累计互动分（不写入专注度）

### 课堂会话

- `POST /api/attention/session/start` - 启动监控会话；可选 `scheduleId` + `courseDate` 绑定课表
- `POST /api/attention/session/:id/stop` - 结束会话并按 BehaviorDetail 写入统计
- `GET /api/schedules/:id/data?date=` - 课程检测数据，含 `boundSessions`（该课该日已绑定的监控会话）
- `GET /api/health` - 健康检查（数据库 + 运行时指标）
- `GET /api/system/metrics` - 运行时指标与连接池（教师）

### 实时警报

- `GET /api/attention/alerts?classroomId=&windowMinutes=10` - 实时课堂警报（全班低专注 / 多人低头 / 持续低专注学生 / 识别率低 / 无数据）

### 学生自助

- `GET /api/student-portal/overview` - 今日专注/互动/连续记录、最近一节课、下一节课与建议
- `GET /api/student-portal/sessions` - 本人课堂记录列表
- `GET /api/student-portal/sessions/:sessionId` - 单节课本人曲线、状态构成、班级均值与互动
- `GET /api/student-portal/growth` - 近 N 周专注时长、互动与正确率趋势
- `GET /api/student-portal/interactions` - 本人互动记录与累计互动分
- `GET /api/student-portal/weekly-reports?weeks=8` - 最近 8 周周报摘要（专注分钟/平均分/互动/正确率）
- `GET /api/student-portal/weekly-reports/:weekStart` - 某一周详情（7 天明细、环比与建议）
- `POST /api/student-portal/weekly-card/share` - 创建 7 天有效的周报分享链接
- `DELETE /api/student-portal/weekly-card/share/:token` - 停止分享
- `GET /api/public/weekly-report/:token` - 公开只读周报（姓名脱敏、不含学号与明细，无需登录）

### 人脸管理

- `POST /api/face/register` - 注册人脸
- `GET /api/face/students` - 获取学生列表
- `POST /api/face/monitoring/analyze` - 分析监控画面

### 专注度数据

- `POST /api/attention/sessions` - 创建专注度会话
- `PUT /api/attention/sessions/:id` - 结束专注度会话
- `GET /api/attention/stats` - 获取专注度统计

## 功能模块

### 系统管理员

1. **教师管理** - 创建教师账号（工号、姓名、职位、年龄、初始密码），编辑档案、重置密码、启用/停用
2. **行政班级** - 为教师分配行政班级，或新建班级并指定班主任；班级转分配后从原教师名下转出
3. **教师视图** - 在教师列表点「查看数据」可临时以该教师身份进入教师端查看班级数据，顶部提供「返回管理员」，无需重新登录

> 管理员账号默认 `admin / 123456`，首次登录后请立即修改密码。

### 教师端

1. **摄像头监控** - 实时监控课堂，查看学生专注度；支持老师电脑摄像头与教室 RTSP 摄像头，RTSP 按教室独立拉流可多教室并发；实时列表按最近 3 秒窗口平均分每 3 秒刷新一次状态，超过 6 秒无新数据即显示未检测；实时看板提供「全班专注偏低 / 多人低头 / 持续低专注学生 / 识别率低 / 无采集」警报
2. **人脸注册** - 注册学生人脸信息
3. **班级管理** - 管理系统中的班级
4. **我的课表** - 按星期与节次编排课程（课名、上课老师、地点），创建/编辑时自动检测时间冲突；绑定班级后点课程进入「课程检测数据」页，可一键导出课后报告（课程概览 / 学生专注明细 / 课堂互动）；页面同时展示「数据可靠性」（识别覆盖率、覆盖不足学生、画面区域差异与提示）与「专注 × 互动」关联分析（参与互动的学生是否更专注）；点任一学生进入个人专注画像
5. **课堂互动** - 按课表课程创建课堂问答（选择题 / 填空题 / 投票，可设分值与权重），进入后可随机点名、点名作答、投票计票，自动累计「互动分」；互动分独立于专注度，可在学生画像中回看；创建后课表对应课程会显示「互动」标记，点开课程可直接「进入答题」
6. **干预建议** - AI 生成课堂干预建议，一键执行后 10 分钟自动回收效果（对比执行前后专注度），在建议浮窗显示「有效 / 不明显」与分数变化
7. **历史回顾** - 查看历史监控数据；支持时间范围（7/30/90 天）与「仅看有数据」，可从课程数据页深链到某一天
8. **报表导出** - 导出专注度报表
9. **首页概览** - 多班级切换（记住上次选择）、专注汇总、学生排行与日汇总

### 学生端

1. **今日** - 今日专注分钟、互动次数、连续记录天数；最近一节课的专注曲线、识别覆盖率与一条小建议；下一节课提醒
2. **我的课堂** - 本人课堂记录列表，点开可看该节课的专注曲线、状态构成、班级均值对比与课堂互动
3. **成长** - 近 12 周专注时长趋势、本周与上周对比、连续记录；可一键生成「我的课堂周报」图片（PNG，可保存分享）；也可生成 **7 天有效的分享链接**（含二维码、分享文案与访问次数，公开页仅展示脱敏后的聚合数据，可随时停止分享）；「历史周报」可回看最近 8 周并查看单周详情
4. **互动** - 累计互动分、答题数、正确率与最近互动记录
5. **我的** - 个人信息、数据与隐私说明（不存原图、同学不可见）、班级均值对比开关

> 学生端只返回当前登录学生本人的数据，不包含其他同学明细，也不提供排名。

### AI 助教

- 支持自然语言提问，自动调用数据工具：班级概览（实时状态按最近 3 秒窗口平均，与监控页一致）、学生详情、专注趋势、排行、课表对比、学生周表现、策略库、生成干预建议
- `course_insights`：按课表对比各门课程/时段，回答「哪节课最容易走神」；课表与实际课堂时间未对齐时自动退化为「星期 + 时段」
- `student_weekly`：回答「某个学生这周怎么样」，给出平均专注、专注时长、互动次数、正确率与环比
- `schedule_overview`：列出班级课表（星期、节次、地点），回答「周三有什么课」
- `student_interactions`：学生近期互动表现（答题数、正确率、互动分、最近作答）
- `data_availability`：班级数据范围（首末日期、帧数、会话数），避免对空数据编造结论
- `course_quality`：某节课的数据质量（识别覆盖率、置信度、低覆盖学生、画面区域差异）
- `course_report`：某节课的班级报告摘要（平均分、高中低占比、突出/需关注学生、互动量）
- 回答要求引用时间窗口、样本量与分数；数据不足时明确说明，不编造统计值
- 回答下方会自动附上「相关页面」按钮（如课程数据页），点击直接跳转
- 系统提示要求：给出课程/班级结论前先检查数据可信度（覆盖率/样本量）
- 学生端「成长」页可生成周报图片（后端 Pillow 渲染 PNG），全程只使用本人数据

## 可观测性与运行

- `GET /api/health`：返回 `database.ok` 与 `runtime` 指标（FPS、帧数、耗时、错误、持久化行数）
- `GET /api/system/metrics`（教师）：运行时指标 + 连接池 + 进程信息；教师端「系统状态」页每 10 秒刷新
- **日志轮转**：默认写入 `backend/logs/app.log`，按天切分保留 14 天；`LOG_FILE=false` 可关闭
- **生产启动**：`backend/start.ps1` 或 `python run_production.py`（waitress 多线程、关闭 debug 与 reloader）

## 工程化与备份

- **GitHub Actions**：`.github/workflows/ci.yml`
  - 前端 Job：`npm ci` → `tsc --noEmit` → `npm run build`
  - 后端 Job：`compileall` + 不依赖数据库/视觉大模型的单测子集（`backend/requirements-ci.txt` 为最小依赖，不含 torch/ultralytics）
- **本地完整检查**：`powershell -ExecutionPolicy Bypass -File scripts\ci.ps1`（后端全量 pytest + 前端类型检查/构建；可用 `DSH_PYTHON` 指向虚拟环境解释器）
- **数据库备份**：`scripts\backup-db.ps1`
  - 使用 `sqlcmd` 执行 `BACKUP DATABASE ... WITH INIT, CHECKSUM`
  - 自动 `RESTORE VERIFYONLY` 校验
  - 默认输出到 `backup\`，保留最近 7 份
  - 云服务器使用 SQL 认证时传 `-SqlUser/-SqlPassword`
- **数据库恢复**：`scripts\restore-db.ps1 -BackupFile <路径>`（默认需输入 `YES` 确认，`-Force` 跳过；恢复前请先停止后端）

## 安全与合规

- **公开注册默认关闭**（`ALLOW_PUBLIC_REGISTER=false`）：账号由管理员或任课教师创建，避免任何人自助注册为教师
- **登录限流**：同一 IP + 用户名连续失败 5 次锁定 5 分钟（单实例内存实现）
- **Cookie**：会话 Cookie 为 `HttpOnly`，`SameSite` 默认 `Lax`；HTTPS 部署可开启 `COOKIE_SECURE`
- **学生账号管理**：班级管理 → 学生 →「账号」，支持单个开通、**批量开通**（自动生成一次性初始密码，可下载 CSV）、重置密码、启用/停用、解绑；学生列表直接显示账号状态；用户名默认使用学号
- **首次登录改密**：新开通或教师重置密码后，学生端会提示修改初始密码（`Users.must_change_password`），修改后自动清除
- **摄像头告知与同意**：监控页展示隐私提示；学生端「我的」可确认同意，记录同意时间与版本（`Students.consent_at / consent_version`）
- **审计日志**：账号开通/重置/解绑、学生同意、报告导出、密码修改写入 `AuditLogs`；教师端「安全审计」页面可查

## 数据口径

- **BehaviorDetail 是唯一事实源**：课堂监控通过 `/api/face/monitoring/analyze?persist=true` 写入，包含逐帧状态、姿态与专注度；会话汇总、课程分析、AI 工具均以它为准。
- **AttentionData 已改为只读兼容视图**（迁移 010）：由 BehaviorDetail（换算为本地时间）+ 归档表 `AttentionDataArchive`（仅未被 BehaviorDetail 覆盖的旧行）组成，历史接口无需改 SQL 即可读到统一数据。
- **监控只写 BehaviorDetail**（不再双写）；`POST /api/attention/record`、`POST /api/attention/save-record` 已停用，返回 410。
- **课堂会话绑定课表**：在「我的课表」点某门课 →「开始上课」，会话会写入 `ClassSessions.schedule_id / course_date`；课程数据、数据质量、专注×互动和 AI 课程对比优先使用绑定关系。
- **时区**：`BehaviorDetail.recorded_at` 为 UTC，视图按 +08:00 换算为本地时间（当前部署时区）。

## 注意事项

1. **摄像头权限**：使用监控功能需授权浏览器访问摄像头
2. **数据库连接**：确保 SQL Server 服务正常运行
3. **模型下载**：首次运行会自动下载 AI 模型，需保持网络连接
4. **端口占用**：确保 5000（后端）与 5188（前端）端口未被其他程序占用
5. **数据权限**：班级 / 学生 / 课堂会话 / 干预建议接口均按归属校验，教师只能访问自己班级的数据，学生只能访问所在班级
6. **日汇总自愈**：`FocusStatDaily` 为空时，首次查询会按最近 14 天自动回填（每个班级每天一次）

## 开发指南

### 添加新的 API 路由

1. 在 `backend/app/routes/` 目录创建新的路由文件
2. 在 `backend/app/__init__.py` 中注册路由 Blueprint
3. 在 `frontend/src/services/` 中添加对应的前端服务函数

### 添加新的页面

1. 在 `frontend/src/pages/` 目录创建页面组件
2. 在 `frontend/src/App.tsx` 中添加路由配置

## 许可证

本项目仅供学习和研究使用。

## 团队信息

| 角色 | 姓名 | 单位 | 联系方式 |
|------|------|------|----------|
| 队长（开发） | 谈健阳 | 广西师范大学 | 19144386896 |
| 队员 | 甘达宇 | 广西师范大学 | 18176220925 |
| 队员 | 庞健雄 | 广西师范大学 | 15676369793 |
| 指导教师 | 李帼 | 广西师范大学 | 18007885039 |
| 指导教师 | 陆声链 | 广西师范大学 | 18176415901 |

## 联系方式

如有问题，请提交 Issue 或联系团队成员。
