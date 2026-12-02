param(
    [string]$Database = 'ClassroomAttention',
    [string]$Server = '.',
    [int]$Keep = 14,
    [string]$SqlUser = '',
    [string]$SqlPassword = ''
)
$ErrorActionPreference = 'Stop'

$project = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $project 'logs'
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir 'backup.log'
$backupScript = Join-Path $project 'scripts\backup-db.ps1'

"=== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') 开始备份 [$Database] ===" |
    Out-File -FilePath $log -Append -Encoding utf8

try {
    & $backupScript -Database $Database -Server $Server -Keep $Keep `
        -SqlUser $SqlUser -SqlPassword $SqlPassword *>> $log
    "=== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') 备份成功 ===" |
        Out-File -FilePath $log -Append -Encoding utf8
} catch {
    "=== $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') 备份失败：$_ ===" |
        Out-File -FilePath $log -Append -Encoding utf8
    throw
}
