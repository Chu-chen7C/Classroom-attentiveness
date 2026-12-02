# 生产部署指南（Windows Server / 大陆云服务器）

> 目标：让校内外老师通过域名随时登录使用，支持「老师电脑摄像头」和「教室固定 RTSP 摄像头」两种模式。
> 适用于：单校区、1~4 个教室同时使用；数据集中在一台服务器。

---

## 1. 先选架构

RTSP 摄像头在教室局域网内，**云服务器默认访问不到**。根据摄像头使用方式选：

### 方案 A：云端全栈（推荐：以老师电脑摄像头为主）

```
老师电脑浏览器 ──HTTPS──> 云服务器（Nginx + Flask + SQL Server + 模型）
                              ▲
                              └── 浏览器摄像头帧上传，服务器推理
```

- 优点：部署最简单，任何能上网的地方都能用；无需碰学校网络
- 缺点：教室固定 RTSP 摄像头无法直接接入
- 适用：老师用笔记本/教室电脑的 USB 摄像头

### 方案 B：云端全栈 + 校园 VPN（推荐：两种摄像头都要）

```
教室 RTSP 摄像头 ── 校园局域网 ── VPN 网关 ── 云服务器
老师电脑浏览器 ─────────── HTTPS ──────────> 云服务器
```

- 在云端和学校之间建一条 VPN（WireGuard / 云企业网 / 路由器 IPSec）
- 云服务器即可直接拉 `rtsp://192.168.x.x`，与老师电脑摄像头共用一套系统
- 需要：学校侧有一台常开设备（路由器或小主机）维持 VPN
- 优点：数据与推理集中在云端，两种摄像头统一
- 缺点：需要网络配置；VPN 断开时 RTSP 不可用

### 方案 C：校内全栈 + 云端反向代理（RTSP 最稳）

```
校内 Windows 小主机（Flask + SQL Server + 模型 + RTSP 拉流）
        │ frpc 主动外连
        ▼
云服务器（Nginx + frps + 域名/HTTPS）──> 老师浏览器
```

- 优点：RTSP 完全本地，延迟最低、不依赖校园 VPN
- 缺点：校内机器断电/断网就不可用；数据在校内
- 适用：教室摄像头固定、网络稳定、以校内使用为主

> **建议**：如果主要是老师电脑摄像头 → 方案 A；如果固定 RTSP 摄像头是主力 → 方案 B 或 C。

---

## 2. 关键限制（上线前必须知道）

| 限制 | 说明 | 处理 |
|---|---|---|
| **多教室 RTSP** | 每个教室一路流，后端按 `classroomId` 维护独立 worker，可同时拉多路 | 受 CPU 与推理锁限制；8C16G 建议同时分析 1~2 路，更多教室加 CPU/GPU |
| **必须 HTTPS** | 浏览器摄像头只在 `https://` 或 `localhost` 下可用 | 域名 + 证书 |
| **大陆域名需备案** | 使用大陆服务器 + 域名必须 ICP 备案 | 提前 7~20 天办理；或用香港/海外服务器 |
| **SQL Server Express 10GB 上限** | 每 1.5 秒/人一条记录，增长快 | 试点可用 Express；长期换 Standard 或定期归档 |
| **时区** | 专注度按 UTC+8 计算 | 服务器时区设为「中国标准时间」并开启 NTP |
| **生产配置失败即退出** | `run_production.py` 不再回退开发配置 | 部署时先看日志排查 `.env` |

---

## 3. 服务器规格

| 项目 | 最低 | 推荐（1~2 教室） | 多教室/GPU |
|---|---|---|---|
| 系统 | Windows Server 2019 | **Windows Server 2022** | 同左 |
| CPU | 4 核 | **8 核** | 16 核 |
| 内存 | 8 GB | **16 GB** | 32 GB |
| 系统盘 | 60 GB SSD | **100 GB SSD** | 100 GB |
| 数据盘 | 100 GB | **200 GB SSD** | 500 GB |
| 带宽 | 3 Mbps | **5~10 Mbps** | 20 Mbps |
| 数据库 | SQL Server Express | Express / Standard | Standard |
| GPU | 不需要 | 不需要 | T4 / A10（可选） |

> 推理是 CPU 密集型；并发教室越多越吃 CPU。先用 8C16G 压测，不够再加。

---

## 4. 部署前准备

> 云服务器怎么买、安全组怎么开、备案怎么走，见 [`CLOUD-SETUP-ALIYUN.md`](CLOUD-SETUP-ALIYUN.md)（含腾讯云对照）。

1. 云服务器（Windows Server 2022，大陆地域）
2. 域名 + ICP 备案
3. SSL 证书（云厂商免费证书或 Let's Encrypt / win-acme）
4. 现有数据库备份文件（`.bak`）
5. 后端代码、前端 `dist`、模型权重
6. 安装包：Python 3.11、ODBC Driver 17、SQL Server 2022、Nginx for Windows、NSSM

---

## 5. 系统初始化

```powershell
# 时区与时间同步
Set-TimeZone -Id "China Standard Time"
w32tm /resync

# 建议关闭自动重启（避免上课时重启），改为手动维护窗口
# 安装 VC++ 运行库、Python 3.11、ODBC Driver 17、SQL Server 2022、Nginx、NSSM
```

SQL Server 安装时选择 **混合模式认证**（SQL Server and Windows Authentication mode），并设置 `sa` 密码。

---

## 6. 数据库

### 6.1 恢复数据库

```powershell
sqlcmd -S . -E -Q "RESTORE DATABASE [ClassroomAttention] FROM DISK = N'D:\backup\ClassroomAttention.bak' WITH REPLACE, CHECKSUM"
```

### 6.2 执行迁移（按顺序）

```powershell
cd C:\classroom-attention-system\backend
Get-ChildItem migrations\*.sql | Sort-Object Name | ForEach-Object {
    Write-Host "执行 $($_.Name)"
    sqlcmd -S . -E -d ClassroomAttention -b -i $_.FullName
}
```

> 全新库先执行 `schema.sql`，再执行 `migrations/001~012`。

### 6.3 创建应用 SQL 账号

```sql
CREATE LOGIN classroom_app WITH PASSWORD = 'REPLACE_WITH_STRONG_PASSWORD';
USE ClassroomAttention;
CREATE USER classroom_app FOR LOGIN classroom_app;
ALTER ROLE db_datareader ADD MEMBER classroom_app;
ALTER ROLE db_datawriter ADD MEMBER classroom_app;
-- 仅首次迁移需要更高权限，迁移完成后不要给 db_owner
```

---

## 7. 后端部署

```powershell
cd C:\classroom-attention-system\backend

# 1) 虚拟环境
C:\Python311\python.exe -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\pip.exe install -r requirements.txt

# 2) 配置 .env（参考 deploy\env.production.example）
Copy-Item ..\deploy\env.production.example .env
notepad .env

# 3) 生成密钥
.\.venv\Scripts\python.exe -c "import secrets;print(secrets.token_urlsafe(48))"
```

`.env` 必须修改：

```ini
FLASK_ENV=production
SECRET_KEY=<随机>
JWT_SECRET_KEY=<随机>
COOKIE_SECURE=true
CORS_ORIGINS=https://your-domain.com
DB_TRUSTED_CONNECTION=no
DB_USER=classroom_app
DB_PASSWORD=<强密码>
```

### 7.1 启动测试

```powershell
cd C:\classroom-attention-system\backend
.\.venv\Scripts\python.exe run_production.py
# 另开窗口
Invoke-WebRequest http://127.0.0.1:5000/api/health -UseBasicParsing
```

配置错误会直接退出并打印原因，不会静默用开发配置启动。

---

## 8. 前端构建

```powershell
cd C:\classroom-attention-system\frontend
npm ci
npm run build
# 产物在 frontend\dist
```

前端默认同源调用 `/api`，无需改 API 地址。

---

## 9. Nginx + HTTPS

1. 下载 Nginx for Windows，解压到 `C:\nginx`
2. 用 `deploy\nginx.conf` 替换 `C:\nginx\conf\nginx.conf`，修改：
   - `server_name your-domain.com`
   - 证书路径
   - 前端 `root` 指到 `C:\classroom-attention-system\frontend\dist`
3. 申请证书（win-acme 示例）：

```powershell
wacs.exe --target manual --host your-domain.com
# 将生成的 fullchain.pem / privkey.pem 放到 C:\nginx\certs
```

4. 启动/重载：

```powershell
cd C:\nginx
.\nginx.exe -t
.\nginx.exe
.\nginx.exe -s reload
```

5. 浏览器访问 `https://your-domain.com`，确认 HTTPS 锁标。

---

## 10. 注册 Windows 服务（开机自启）

使用 NSSM：

```powershell
cd C:\classroom-attention-system\deploy
.\install-service.ps1 -PythonExe "C:\classroom-attention-system\backend\.venv\Scripts\python.exe" -NssmPath "C:\tools\nssm\nssm.exe"
```

脚本会：
- 注册 `ClassroomAttentionBackend`
- 设置工作目录、日志、自动重启、开机启动
- 日志在 `backend\logs\service-out.log` / `service-err.log`

Nginx 也可注册为服务（脚本末尾有示例）。

---

## 11. 防火墙

```powershell
# 只开放 443（和按需 80）
New-NetFirewallRule -DisplayName "HTTPS 443" -Direction Inbound -Protocol TCP -LocalPort 443 -Action Allow
New-NetFirewallRule -DisplayName "HTTP 80" -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow

# 确认 5000 / 1433 没有公网入站规则
Get-NetFirewallRule | Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' } |
    Format-Table DisplayName, Action
```

后端 `.env` 里 `HOST=127.0.0.1`，只让 Nginx 访问。

---

## 12. 备份

### 12.1 手动备份

```powershell
cd C:\classroom-attention-system
.\scripts\backup-db.ps1 -SqlUser classroom_app -SqlPassword "<密码>" -Keep 14
```

> 脚本默认 Windows 认证；传入 `-SqlUser/-SqlPassword` 使用 SQL 账号。

### 12.2 每日自动备份

```powershell
cd C:\classroom-attention-system\deploy
.\backup-task.ps1 -SqlUser classroom_app -SqlPassword "<密码>" -Keep 14
```

任务每天 02:30 执行，日志在 `logs\backup.log`。

### 12.3 恢复

```powershell
.\scripts\restore-db.ps1 -BackupFile D:\backup\ClassroomAttention-xxx.bak -Force -SqlUser classroom_app -SqlPassword "<密码>"
```

---

## 13. 摄像头接入

### 13.1 老师电脑摄像头（方案 A/B）

1. 老师用 Chrome/Edge 打开 `https://your-domain.com`
2. 教师登录 → 摄像头监控 → 允许浏览器使用摄像头
3. 选择班级，开始监控

> 必须 HTTPS；如果提示无法打开摄像头，检查浏览器权限和证书是否受信任。

### 13.2 教室 RTSP 摄像头（方案 B：云端 + 校园 VPN）

1. 在云端与学校之间建立 VPN（WireGuard 推荐，或云企业网）
2. 确认云端能访问 `rtsp://192.168.x.x:554/...`
3. `.env` 中的 `CAMERA_RTSP_URL` 是默认地址；不同教室可在前端启动时传各自的 `rtspUrl`，也可以统一在 `.env` 配置
4. 重启后端服务；前端「摄像头监控 → RTSP 模式」选择对应班级启动

> 多教室可同时拉流：后端按 `classroomId` 维护独立 worker。
> 每路 MJPEG 预览会占用 1 个 WSGI 线程，`WAITRESS_THREADS` 建议 ≥ 教室数 × 2 + 4（例如 4 个教室用 16）。
> 查看当前在拉的流：`GET /api/face/monitoring/rtsp/workers`（教师仅返回自己班级）。

### 13.3 方案 C（校内全栈 + frp）

云端：

```ini
# frps.ini
[common]
bind_port = 7000
```

校内：

```ini
# frpc.ini
[common]
server_addr = your-cloud-ip
server_port = 7000

[web]
type = tcp
local_ip = 127.0.0.1
local_port = 5000
remote_port = 5000
```

云端 Nginx `proxy_pass http://127.0.0.1:5000;`，其余部署步骤同第 6~10 节（在校内机器执行）。

---

## 14. 多教室说明

| 模式 | 并发 | 说明 |
|---|---|---|
| 老师电脑摄像头 | 支持多教室同时 | 每个老师独立上传，服务器按请求推理；CPU 足够即可 |
| RTSP 摄像头 | 支持多教室同时 | 每个 `classroomId` 独立 worker/线程与独立流；MJPEG 每路占 1 个 WSGI 线程 |

注意：

1. 每个教室在启动 RTSP 时传自己的 `classroomId`（前端已自动携带），后端按教室隔离状态、预览、入库
2. 推理仍由全局 `monitor_analyze_lock` 串行化：多路同时分析时，帧会按可用算力排队/跳帧，不会互相破坏数据
3. `WAITRESS_THREADS` 要 ≥ 教室数 × 2 + 4；4 个教室建议 16
4. 8C16G 同时分析 1~2 路较稳；路数更多时提高 CPU 或加 GPU
5. 查看在拉流列表：`GET /api/face/monitoring/rtsp/workers`

---

## 15. 上线检查清单

- [ ] 域名已备案、HTTPS 可访问
- [ ] 服务器时区为中国标准时间，NTP 正常
- [ ] `.env`：`FLASK_ENV=production`、强随机 `SECRET_KEY/JWT_SECRET_KEY`、`COOKIE_SECURE=true`
- [ ] `CORS_ORIGINS` 只填正式域名
- [ ] `ALLOW_PUBLIC_REGISTER=false`
- [ ] SQL 使用独立账号，未使用 `sa`
- [ ] 5000 / 1433 未暴露公网
- [ ] 后端服务开机自启，`/api/health` 正常
- [ ] 前端 `dist` 已更新，强制刷新无旧缓存
- [ ] admin 默认密码已修改
- [ ] 用 admin 创建教师账号、分配行政班级
- [ ] 教师登录、开摄像头、产生数据、实时页显示正常
- [ ] 每日备份任务已跑通，能恢复
- [ ] 学生/家长个人信息告知与同意流程明确

---

## 16. 升级流程

```powershell
# 1) 备份
.\scripts\backup-db.ps1 -SqlUser classroom_app -SqlPassword "<密码>"

# 2) 停止后端服务
nssm stop ClassroomAttentionBackend

# 3) 拉取代码 / 覆盖文件，执行新迁移
cd backend
Get-ChildItem migrations\*.sql | Sort-Object Name | ForEach-Object { sqlcmd -S . -E -d ClassroomAttention -b -i $_.FullName }

# 4) 安装新依赖
.\.venv\Scripts\pip.exe install -r requirements.txt

# 5) 重新构建前端
cd ..\frontend
npm ci; npm run build

# 6) 启动服务
nssm start ClassroomAttentionBackend
Invoke-WebRequest https://your-domain.com/api/health -UseBasicParsing
```

---

## 17. 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| 浏览器无法开摄像头 | 非 HTTPS / 权限拒绝 | 用 https 域名；检查浏览器摄像头权限 |
| 登录后立刻 401 | Cookie 非 Secure 或跨域 | `COOKIE_SECURE=true`、`CORS_ORIGINS` 与访问域名一致 |
| 页面 404 刷新失败 | Nginx 未配置 SPA 回退 | `try_files $uri $uri/ /index.html` |
| RTSP 启动失败 | 云端访问不到内网 | 检查 VPN / 端口 / 摄像头账号密码 |
| 实时页一直「未检测」 | 数据超过 6 秒未更新 | 检查监控是否在跑；可调大 `REALTIME_STALE_SECONDS` |
| 上传帧超时 | 带宽不足或 CPU 跑满 | 提高带宽/降低检测频率/加 CPU |
| 服务启动即退出 | 生产配置校验失败 | 看 `service-err.log` 与 `run_production.py` 输出 |

---

## 18. 成本参考（不含开发）

| 项目 | 参考 |
|---|---|
| 8C16G Windows + 200G + 5M | ¥400~800/月 |
| 域名 + 备案 | ¥50~100/年，备案免费 |
| SSL | 免费 |
| SQL Server Standard（可选） | +¥700~1500/月 |
| 校园 VPN 网关（可选） | 路由器/小主机一次性 ¥300~1000 |

> 具体以云厂商实时价格为准。
