# 校内主机 + 云端 frp 入口部署指南（多老师登录）

> 适用：学校有一台可以长期开机的 Windows 电脑；预算优先。
> 云端只做入口（¥68/年轻量 2C2G），业务、数据库、推理、RTSP 全部在校内主机。

---

## 1. 架构

```
老师浏览器 ──HTTPS──> 云端轻量服务器（Nginx + frps + 域名证书）
                              │  frp 加密隧道（7000）
                              ▼
                     校内 Windows 主机
                     ├── Flask (127.0.0.1:5000)
                     ├── SQL Server
                     ├── 模型推理
                     └── RTSP 摄像头（局域网直连）
```

- 云端：静态前端 + HTTPS + 反向代理，2C2G 足够
- 校内：完整业务与数据，RTSP 无跨网问题
- 老师在任何地方访问 `https://你的域名`

---

## 2. 准备清单

| 项目 | 要求 |
|---|---|
| 云端 | 轻量应用服务器 2C2G，Ubuntu 22.04，1 年（确认支持备案） |
| 校内主机 | Windows 10/11 或 Server，8 核 16G，512G SSD，长期开机 |
| 域名 | 已完成实名认证；大陆服务器需 ICP 备案 |
| 网络 | 学校宽带上行 ≥5 Mbps；校内主机固定内网 IP |
| 软件 | 校内：Python 3.11、ODBC 17、SQL Server 2022、NSSM |
| 证书 | 阿里云免费证书或 Let's Encrypt |

---

## 3. 云端部署（Ubuntu 22.04）

### 3.1 登录与基础环境

```bash
ssh root@<云端公网IP>

apt update && apt upgrade -y
apt install -y nginx certbot python3-certbot-nginx unzip curl
```

### 3.2 安装 frps

```bash
# 下载 frp（版本可换最新）
curl -L -o /tmp/frp.tgz \
  https://github.com/fatedier/frp/releases/download/v0.61.1/frp_0.61.1_linux_amd64.tar.gz
tar -xzf /tmp/frp.tgz -C /tmp
mv /tmp/frp_0.61.1_linux_amd64 /opt/frp
chmod +x /opt/frp/frps
```

> GitHub 下载慢时，可在本机下载后 `scp` 上传，或使用国内镜像。

### 3.3 配置 frps

```bash
# 生成 token，两边必须一致
openssl rand -hex 32

cp deploy/frp/frps.toml /opt/frp/frps.toml
vi /opt/frp/frps.toml
# 修改 auth.token
```

`frps.toml` 关键项：

```toml
bindPort = 7000
proxyBindAddr = "127.0.0.1"
allowPorts = [{ start = 7500, end = 7500 }]
auth.method = "token"
auth.token = "<随机 token>"
transport.tls.force = true
```

### 3.4 注册 frps 服务

```bash
cat >/etc/systemd/system/frps.service <<'EOF'
[Unit]
Description=frps
After=network.target

[Service]
Type=simple
ExecStart=/opt/frp/frps -c /opt/frp/frps.toml
Restart=always
RestartSec=5
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now frps
systemctl status frps --no-pager
```

### 3.5 部署前端静态文件

在开发机/校内主机构建：

```powershell
cd frontend
npm ci
npm run build
```

上传 `dist` 到云端：

```powershell
scp -r dist\* root@<云端IP>:/var/www/classroom/dist/
```

> 云端 2G 内存不建议跑 `npm run build`，本地构建后上传更稳。

### 3.6 配置 Nginx

```bash
mkdir -p /var/www/classroom/dist
cp deploy/frp/nginx-classroom.conf /etc/nginx/sites-available/classroom.conf
vi /etc/nginx/sites-available/classroom.conf
# 修改 server_name / 证书路径

ln -sf /etc/nginx/sites-available/classroom.conf /etc/nginx/sites-enabled/classroom.conf
rm -f /etc/nginx/sites-enabled/default    # 如存在
nginx -t
systemctl reload nginx
```

### 3.7 证书

```bash
# 域名已解析、80 端口可访问后
certbot --nginx -d your-domain.com
```

如果 ICP 尚未通过，可先在阿里云申请免费证书，把 `fullchain.pem` / `privkey.pem` 上传到
`/etc/nginx/certs/`，并修改 Nginx 证书路径。

### 3.8 云端防火墙

阿里云轻量控制台 → 防火墙：

| 端口 | 来源 | 用途 |
|---|---|---|
| 22 | 管理员 IP | SSH |
| 80 | 0.0.0.0/0 | 证书/跳转 |
| 443 | 0.0.0.0/0 | HTTPS |
| 7000 | **学校出口 IP**（动态则 0.0.0.0/0） | frp |

如果 Ubuntu 开了 ufw：

```bash
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 7000/tcp
ufw enable
```

---

## 4. 校内 Windows 主机部署

### 4.1 基础设置

- 设置固定内网 IP
- 电源选项：**从不睡眠 / 从不休眠**
- 设置时区为中国标准时间并开启 NTP
- 安装 Python 3.11、ODBC Driver 17、SQL Server 2022、NSSM
- 关闭自动重启（Windows Update 改手动）

### 4.2 部署后端

按 [`../DEPLOYMENT.md`](../DEPLOYMENT.md) 第 6~7 节：

1. 恢复数据库 + 执行 `migrations/001~012`
2. 创建 SQL 账号 `classroom_app`
3. 安装依赖、配置 `.env`

校内主机 `.env` 关键项：

```ini
FLASK_ENV=production
HOST=127.0.0.1
PORT=5000
WAITRESS_THREADS=16
SECRET_KEY=<随机>
JWT_SECRET_KEY=<随机>
COOKIE_SECURE=true
CORS_ORIGINS=https://your-domain.com
TRUST_PROXY_HEADERS=true
DB_SERVER=127.0.0.1
DB_DATABASE=ClassroomAttention
DB_TRUSTED_CONNECTION=no
DB_USER=classroom_app
DB_PASSWORD=<强密码>
```

> 前端由云端 Nginx 提供，校内后端只提供 `/api`。

### 4.3 注册后端服务

```powershell
cd C:\classroom-attention-system\deploy
.\install-service.ps1 -PythonExe "C:\classroom-attention-system\backend\.venv\Scripts\python.exe" -NssmPath "C:\tools\nssm\nssm.exe"
```

验证：

```powershell
Invoke-WebRequest http://127.0.0.1:5000/api/health -UseBasicParsing
```

### 4.4 安装 frpc

1. 下载 `frp_0.61.1_windows_amd64.zip`，解压到 `C:\frp`
2. 复制 `deploy/frp/frpc.toml` 到 `C:\frp\frpc.toml`
3. 修改：

```toml
serverAddr = "your-domain.com"     # 或云端公网 IP
auth.token = "<与云端一致>"
```

4. 注册服务：

```powershell
cd C:\classroom-attention-system\deploy\frp
.\install-frpc-service.ps1 -FrpcExe "C:\frp\frpc.exe" -ConfigPath "C:\frp\frpc.toml" -NssmPath "C:\tools\nssm\nssm.exe"
```

5. 查看日志：`C:\frp\logs\frpc-out.log`，应出现 `start proxy success`

### 4.5 验证链路

| 位置 | 命令 | 期望 |
|---|---|---|
| 校内 | `Invoke-WebRequest http://127.0.0.1:5000/api/health` | 200 |
| 云端 | `curl http://127.0.0.1:7500/api/health` | 200 |
| 电脑 | 浏览器打开 `https://your-domain.com` | 登录页 |
| 云端 | `systemctl status frps` | active |

---

## 5. 多老师使用

1. 管理员登录 → 教师管理 → 新建教师（工号/姓名/职位/年龄/初始密码）
2. 分配行政班级
3. 老师用 `https://域名` + 工号登录，任何网络均可
4. 每个老师只能看到自己班级的数据

并发参考（8C16G 校内主机）：

| 场景 | 能力 |
|---|---|
| 老师浏览数据/AI 助教 | 3~5 人流畅 |
| 同时开摄像头监控 | 1~2 个教室 |
| 同时 RTSP 拉流 | 1~2 路稳定，更多需加 CPU/GPU |

---

## 6. 安全要点

- frp token 用 `openssl rand -hex 32`，不要用示例值
- 云端 7000 端口尽量只放行学校出口 IP
- `proxyBindAddr = "127.0.0.1"`：7500 不暴露公网
- 只开 80/443；SSH 限制管理员 IP
- 修改 admin 默认密码
- 校内主机防火墙不开放 5000
- 定期备份数据库到移动硬盘/OSS

---

## 7. 常见问题

| 现象 | 排查 |
|---|---|
| 502 Bad Gateway | 校内后端没起 / frpc 没连上；看 `frpc-out.log`、`frps` 日志 |
| 登录后 401 循环 | `COOKIE_SECURE`/`CORS_ORIGINS` 与域名不一致；清 Cookie 重试 |
| 页面刷新 404 | Nginx 缺 `try_files ... /index.html` |
| 摄像头无法打开 | 必须 HTTPS；检查浏览器权限 |
| MJPEG 画面卡住 | Nginx `/api/` 需 `proxy_buffering off` |
| 实时页一直未检测 | 校内监控是否在跑；`REALTIME_STALE_SECONDS` 可调大 |
| frpc 连不上 | 云端 7000 未放行 / token 不一致 / TLS 配置不一致 |

---

## 8. 备份与升级

```powershell
# 校内主机每日备份
cd C:\classroom-attention-system
.\scripts\backup-db.ps1 -SqlUser classroom_app -SqlPassword "<密码>" -Keep 14

# 注册计划任务
cd deploy
.\backup-task.ps1 -SqlUser classroom_app -SqlPassword "<密码>" -Keep 14
```

升级：

1. 备份数据库
2. 停 `ClassroomAttentionBackend`
3. 覆盖后端代码、执行新迁移
4. 重新构建前端并上传 `dist` 到云端
5. 启动后端，验证 `/api/health`
