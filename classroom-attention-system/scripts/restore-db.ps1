param(
    [Parameter(Mandatory = $true)][string]$BackupFile,
    [string]$Database = 'ClassroomAttention',
    [string]$Server = '.',
    [switch]$Force,
    [string]$SqlUser = '',
    [string]$SqlPassword = ''
)
$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $BackupFile)) { throw "备份文件不存在：$BackupFile" }
$file = (Resolve-Path -LiteralPath $BackupFile).Path

if ($SqlUser) {
    $authArgs = @('-U', $SqlUser, '-P', $SqlPassword)
} else {
    $authArgs = @('-E')
}

Write-Host '恢复会覆盖当前数据库，请先停止后端服务（start.ps1 / run.py）。' -ForegroundColor Yellow
if (-not $Force) {
    $answer = Read-Host "确认恢复 [$Database]？输入 YES 继续"
    if ($answer -ne 'YES') { Write-Host '已取消。'; exit 1 }
}

$sql = @"
ALTER DATABASE [$Database] SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
RESTORE DATABASE [$Database] FROM DISK = N'$file' WITH REPLACE, CHECKSUM;
ALTER DATABASE [$Database] SET MULTI_USER;
"@

Write-Host "恢复数据库 [$Database] <- $file" -ForegroundColor Cyan
& sqlcmd -S $Server @authArgs -b -Q $sql
if ($LASTEXITCODE -ne 0) { throw "恢复失败（sqlcmd exit $LASTEXITCODE）" }

Write-Host '恢复完成，请重新启动后端。' -ForegroundColor Green
