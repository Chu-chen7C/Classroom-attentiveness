param(
    [string]$ServiceName = 'ClassroomAttentionBackend',
    [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
    [string]$PythonExe = 'C:\Python311\python.exe',
    [string]$NssmPath = 'C:\tools\nssm\nssm.exe'
)
$ErrorActionPreference = 'Stop'

$backend = Join-Path $ProjectRoot 'backend'
if (-not (Test-Path -LiteralPath $backend)) { throw "未找到后端目录：$backend" }
if (-not (Test-Path -LiteralPath $PythonExe)) { throw "未找到 Python：$PythonExe（用 -PythonExe 指定）" }
if (-not (Test-Path -LiteralPath $NssmPath)) {
    throw "未找到 NSSM：$NssmPath。请从 https://nssm.cc/download 下载解压，并用 -NssmPath 指定 nssm.exe"
}

$logDir = Join-Path $backend 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

if (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue) {
    Write-Host "服务已存在，先停止并移除：$ServiceName"
    & $NssmPath stop $ServiceName 2>$null | Out-Null
    Start-Sleep -Seconds 2
    & $NssmPath remove $ServiceName confirm | Out-Null
}

Write-Host "安装 Windows 服务：$ServiceName"
& $NssmPath install $ServiceName $PythonExe 'run_production.py'
& $NssmPath set $ServiceName AppDirectory $backend
& $NssmPath set $ServiceName AppStdout (Join-Path $logDir 'service-out.log')
& $NssmPath set $ServiceName AppStderr (Join-Path $logDir 'service-err.log')
& $NssmPath set $ServiceName AppRotateFiles 1
& $NssmPath set $ServiceName AppRotateOnline 1
& $NssmPath set $ServiceName AppRotateBytes 10485760
& $NssmPath set $ServiceName Start SERVICE_AUTO_START
& $NssmPath set $ServiceName AppExit Default Restart
& $NssmPath set $ServiceName AppRestartDelay 5000
& $NssmPath set $ServiceName AppThrottle 1500
& $NssmPath start $ServiceName

Start-Sleep -Seconds 3
Get-Service -Name $ServiceName | Format-Table Name, Status, StartType -AutoSize

Write-Host ''
Write-Host "后端服务已安装：$ServiceName" -ForegroundColor Green
Write-Host "日志目录：$logDir"
Write-Host "自检：Invoke-WebRequest http://127.0.0.1:5000/api/health -UseBasicParsing"
Write-Host ''
Write-Host '如需把 Nginx 也注册为服务（示例）：' -ForegroundColor DarkGray
Write-Host "  & '$NssmPath' install ClassroomAttentionNginx C:\nginx\nginx.exe"
Write-Host "  & '$NssmPath' set ClassroomAttentionNginx AppDirectory C:\nginx"
Write-Host "  & '$NssmPath' set ClassroomAttentionNginx Start SERVICE_AUTO_START"
