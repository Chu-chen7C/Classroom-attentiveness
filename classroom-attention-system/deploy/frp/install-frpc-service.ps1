param(
    [string]$ServiceName = 'ClassroomFrpc',
    [string]$FrpcExe = 'C:\frp\frpc.exe',
    [string]$ConfigPath = 'C:\frp\frpc.toml',
    [string]$NssmPath = 'C:\tools\nssm\nssm.exe',
    [string]$LogDir = 'C:\frp\logs'
)
$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $FrpcExe)) { throw "未找到 frpc.exe：$FrpcExe" }
if (-not (Test-Path -LiteralPath $ConfigPath)) { throw "未找到 frpc.toml：$ConfigPath" }
if (-not (Test-Path -LiteralPath $NssmPath)) {
    throw "未找到 NSSM：$NssmPath。请从 https://nssm.cc/download 下载，并用 -NssmPath 指定 nssm.exe"
}

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

if (Get-Service -Name $ServiceName -ErrorAction SilentlyContinue) {
    Write-Host "服务已存在，先停止并移除：$ServiceName"
    & $NssmPath stop $ServiceName 2>$null | Out-Null
    Start-Sleep -Seconds 2
    & $NssmPath remove $ServiceName confirm | Out-Null
}

Write-Host "安装 Windows 服务：$ServiceName"
& $NssmPath install $ServiceName $FrpcExe "-c" $ConfigPath
& $NssmPath set $ServiceName AppDirectory (Split-Path -Parent $FrpcExe)
& $NssmPath set $ServiceName AppStdout (Join-Path $LogDir 'frpc-out.log')
& $NssmPath set $ServiceName AppStderr (Join-Path $LogDir 'frpc-err.log')
& $NssmPath set $ServiceName AppRotateFiles 1
& $NssmPath set $ServiceName AppRotateOnline 1
& $NssmPath set $ServiceName AppRotateBytes 10485760
& $NssmPath set $ServiceName Start SERVICE_AUTO_START
& $NssmPath set $ServiceName AppExit Default Restart
& $NssmPath set $ServiceName AppRestartDelay 5000

& $NssmPath start $ServiceName
Start-Sleep -Seconds 3
Get-Service -Name $ServiceName | Format-Table Name, Status, StartType -AutoSize

Write-Host ''
Write-Host "frpc 服务已安装：$ServiceName" -ForegroundColor Green
Write-Host "日志：$LogDir"
Write-Host "验证：在云端执行 curl http://127.0.0.1:7500/api/health"
