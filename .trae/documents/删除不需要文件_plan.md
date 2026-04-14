# 删除不需要文件计划

## 项目研究结论

经过分析 `d:\专注度\前端1\classroom-attention-system` 项目，发现以下情况：

### 核心文件结构
- `src/` - 主要源代码目录（React + TypeScript + Vite）
- `package.json` - 项目依赖配置
- `tsconfig.json`, `vite.config.ts` - 构建配置文件
- `index.html` - 入口 HTML 文件

### 不需要的文件/目录
1. **`open-cv-learning-code/`** - 完整的 OpenCV 学习代码文件夹，包含：
   - 大量 Python 学习脚本
   - 图像和视频示例文件
   - .vs 和 .vscode 配置（VS 项目配置）
   - 模型权重文件（yolov4-tiny, caffemodel 等）
   
   这个目录与前端 React 项目完全无关，是学习资源，可以安全删除。

2. **`vite.config.ts.timestamp-1774604340713-02187b196e8628.mjs`** - Vite 临时文件，构建时生成的缓存文件，可删除。

## 待删除的文件和目录

| 路径 | 类型 | 原因 |
|------|------|------|
| `d:\专注度\前端1\classroom-attention-system\open-cv-learning-code\` | 目录 | OpenCV 学习代码，与项目无关 |
| `d:\专注度\前端1\classroom-attention-system\vite.config.ts.timestamp-1774604340713-02187b196e8628.mjs` | 文件 | Vite 临时缓存文件 |

## 执行步骤

1. 删除 `open-cv-learning-code` 目录及其所有内容
2. 删除 Vite 临时时间戳文件

## 风险评估

**低风险**：删除的文件都是与 React 前端项目无关的资源。项目核心文件（src/、package.json、配置文件等）完全保留。

## 注意事项

- 确保后端服务（已运行）不受影响
- 前端开发服务器如在运行，删除临时文件可能需要重启
