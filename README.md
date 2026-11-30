# 课堂专注度智能分析系统

基于计算机视觉与大语言模型的课堂学生专注度实时分析系统。通过摄像头采集画面，结合人脸识别、人体姿态与行为检测，对每位学生的专注状态（高 / 中 / 低）进行量化评估；内置 AI Agent 智能助教，可通过自然语言对话完成学情分析、趋势解读与干预建议生成，为教师提供实时监控、历史回顾与智能化决策支持。

**Gitee 仓库：** <https://gitee.com/tianyou_y/Classroom-attentiveness>

***

## AI 能力亮点

| 能力            | 说明                                                                                             |
| ------------- | ---------------------------------------------------------------------------------------------- |
| AI Agent 智能助教 | 基于 GLM 大模型 + Function Calling 的多步推理 Agent，可自主规划并调用 8 类教学数据工具（班级概览、学生详情、排名、趋势、策略检索、干预创建等）回答学情问题 |
| RAG 检索增强      | 课堂干预策略知识库 + 检索增强生成，使建议有据可依（附证据链）                                                               |
| 实时 AI 建议      | 每隔固定周期将全班专注度统计送入 LLM，生成结构化教学干预建议                                                               |
| 端云协同推理        | 人脸检测 / 姿态估计 / 行为分类在本地 CPU/GPU 推理（YuNet+SFace、YOLO），语义分析与建议生成由云端大模型完成，兼顾隐私与智能                   |
| 隐私优先设计        | 仅提取人脸特征值用于识别，不保存原始图像，符合校园数据合规要求                                                                |

***

## 核心功能

| 模块      | 说明                                         |
| ------- | ------------------------------------------ |
| 实时监控    | 摄像头 / 网络摄像头（RTSP/MJPEG）画面实时分析，展示全班专注度与行为状态 |
| 人脸识别    | 检测并匹配已注册学生身份                               |
| 专注度评分   | 融合表情、姿态、行为等多维信号，输出高 / 中 / 低等级              |
| 行为检测    | 识别趴桌、举手、写字、聊天、低头等课堂行为                      |
| AI 学习分析 | AI 助教对话式学情分析：趋势对比、易走神时段、个别学生预警             |
| 历史与报表   | 会话记录、趋势统计、数据导出                             |
| 我的课表    | 教师按「星期 + 节次」编排课程（课名、上课老师、地点），绑定班级后下钻到「课程检测数据」与「学生个人专注画像」（曲线、状态带、需关注时段、班级对比） |
| 课堂互动    | 按课表课程创建课堂问答（选择/填空，可设分值与权重），点名作答累计「互动分」，独立于专注度、计入学生课堂表现 |
| 学生门户    | 学生账号登录查看说明（采集与分析在教师端完成）                    |

***

## 系统架构

```
摄像头(本地/RTSP) → Flask 后端（OpenCV/YOLO 边缘推理：人脸、姿态、行为）
                        │
                        ├─ 专注度融合评分 → SQL Server（AttentionData 等）
                        │        │
                        │        └→ 定时统计 → GLM 大模型 → 结构化干预建议
                        │
                        └─ AI Agent（Function Calling × 8 工具 + RAG 策略检索）
                                 │
React 18 前端（实时仪表盘 / 历史分析 / AI 助教对话）←— REST 轮询 + MJPEG 流
```

***

## 技术栈

| 层级 | 技术                                                          |
| -- | ----------------------------------------------------------- |
| 后端 | Python 3.8+、Flask、SQL Server（实时为 HTTP 轮询 + MJPEG，非 WebSocket）       |
| 前端 | React 18、TypeScript、Vite、Ant Design 5                       |
| 视觉 | YOLO11n-pose、YuNet / SFace（OpenCV）、自训练 YOLO11n-cls / detect |

***

## 仓库说明

本仓库仅包含**可运行与复现项目所需的核心内容**：

- ✅ 前后端源码（`classroom-attention-system/`）

- ✅ 依赖配置（`requirements.txt`、`package.json`、`package-lock.json`）

- ✅ 环境示例（`backend/.env.example`）

- ✅ 数据库脚本（`schema.sql`、迁移脚本）

- ✅ 模型下载脚本（`scripts/download_models.py`）

- ✅ 前端静态资源（图标 SVG 等）

以下内容**不会**提交到 Git（由 `.gitignore` 自动排除，需在本地自行准备）：

- ❌ `node_modules/`、`venv/`、`.idea/` 等本地环境

- ❌ `dist/`、`build/` 等构建产物

- ❌ `.env` 等含密钥的配置文件

- ❌ `*.pt` 基础模型权重（运行前执行 `scripts/download_models.py`）

  ✅ 例外：`backend/models/attention_cls_best.pt`、`backend/models/behavior_det_best.pt` 两个**自训练权重**随仓库提供，clone 后即可用。

- ❌ `uploads/` 运行时上传的人脸与训练图片

- ❌ 日志、缓存、数据集与训练产物

更详细的目录说明、API 与配置项见：[`classroom-attention-system/README.md`](classroom-attention-system/README.md)

***

## 项目结构

```
.
├── README.md                          # 本文件（仓库总览）
├── classroom-attention-system/        # 主项目目录
│   ├── README.md                      # 详细安装与 API 文档
│   ├── backend/                       # Flask 后端
│   │   ├── app/                       # 路由、服务、视觉算法
│   │   ├── requirements.txt
│   │   ├── .env.example               # 环境变量模板（复制为 .env）
│   │   ├── schema.sql
│   │   └── scripts/download_models.py # 下载 AI 模型
│   └── frontend/                      # React 前端
│       ├── package.json
│       └── src/
└── push-gitee.ps1                     # 本地推送到 Gitee 的辅助脚本（可选）
```

***

## 快速开始

### 环境要求

- Windows 10/11（推荐）

- Python 3.8+

- Node.js 16+

- SQL Server 2019+（支持 Windows 集成身份验证）

### 1. 克隆仓库

```bash
git clone https://gitee.com/tianyou_y/Classroom-attentiveness.git
cd Classroom-attentiveness/classroom-attention-system
```

### 2. 后端

```bash
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

copy .env.example .env
# 编辑 .env：配置 DB_SERVER、DB_DATABASE 等

python init_db.py
python scripts/download_models.py
python scripts/download_models.py --yolo11

python run.py
```

后端默认地址：`http://127.0.0.1:5000`

### 3. 前端

新开终端：

```bash
cd classroom-attention-system/frontend
npm install
npm run dev
```

前端默认地址：`http://localhost:3000`

### 4. 使用

1. 浏览器打开 `http://localhost:3000`
2. 注册 / 登录教师账号
3. 在「人脸注册」录入学生人脸
4. 进入「摄像头监控」或「实时监控」开始使用

***

## 配置要点

复制 `backend/.env.example` 为 `backend/.env`，至少配置：

| 变量                      | 说明                                        |
| ----------------------- | ----------------------------------------- |
| `DB_SERVER`             | SQL Server 实例名                            |
| `DB_DATABASE`           | 数据库名                                      |
| `DB_DRIVER`             | ODBC 驱动，如 `ODBC Driver 17 for SQL Server` |
| `DB_TRUSTED_CONNECTION` | Windows 身份验证填 `yes`                       |
| `SECRET_KEY`            | Flask / JWT 密钥（自行生成）                      |

AI 互动建议（可选）需配置 `GLM_API_KEY` 等，详见 `.env.example`。

***

## 团队信息

| 角色     | 姓名    | 单位       | 联系方式          |
| ------ | ----- | -------- | ------------- |
| 队长（开发） | *谈健阳* | *广西师范大学* | *19144386896* |
| 队员     | *甘达宇*  | *广西师范大学* | 18176220925   |
| 队员     | *庞健雄*  | *广西师范大学* | 15676369793   |
| 指导教师   | *李帼*  | *广西师范大学* | *18007885039* |
| 指导教师   | *陆声链* | *广西师范大学* | 18176415901   |

> 主项目团队共 5 人。参赛平台填报时请与报名系统登记的成员逐一对齐；若报名表仅登记 2 人，则演示文稿按 2 人呈现，不与本表混淆。

***

## 许可证

本项目仅供学习与研究使用。

如有问题，请在 Gitee 仓库提交 Issue。
