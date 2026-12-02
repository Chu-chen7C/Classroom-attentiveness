param(
    [string]$Database = 'ClassroomAttention',
    [string]$Server = '.',
    [string]$OutDir = (Join-Path $PSScriptRoot '..\..\backup'),
    [int]$Keep = 7,
    [string]$SqlUser = '',
    [string]$SqlPassword = ''
)
$ErrorActionPreference = 'Stop'

# 默认 Windows 集成认证；传入 SqlUser 后使用 SQL 账号认证（云服务器推荐）
if ($SqlUser) {
    $authArgs = @('-U', $SqlUser, '-P', $SqlPassword)
} else {
    $authArgs = @('-E')
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$OutDir = (Resolve-Path $OutDir).Path
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$file = Join-Path $OutDir "$Database-$stamp.bak"

Write-Host "备份数据库 [$Database] -> $file" -ForegroundColor Cyan
& sqlcmd -S $Server @authArgs -b -Q "BACKUP DATABASE [$Database] TO DISK = N'$file' WITH INIT, CHECKSUM"
if ($LASTEXITCODE -ne 0) { throw "备份失败（sqlcmd exit $LASTEXITCODE）" }

Write-Host '校验备份文件...' -ForegroundColor Cyan
& sqlcmd -S $Server @authArgs -b -Q "RESTORE VERIFYONLY FROM DISK = N'$file' WITH CHECKSUM"
if ($LASTEXITCODE -ne 0) { throw "备份校验失败（sqlcmd exit $LASTEXITCODE）" }

# 只保留最近 N 份
Get-ChildItem -Path $OutDir -Filter "$Database-*.bak" |
    Sort-Object LastWriteTime -Descending |
    Select-Object -Skip $Keep |
    ForEach-Object {
        Remove-Item -LiteralPath $_.FullName -Force
        Write-Host "已清理旧备份: $($_.Name)" -ForegroundColor DarkGray
    }

$size = [math]::Round((Get-Item $file).Length / 1MB, 2)
Write-Host "备份完成：$file（$size MB）" -ForegroundColor Green
