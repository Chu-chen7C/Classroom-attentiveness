param(
    [string]$TaskName = 'ClassroomAttention-Backup',
    [string]$RunAt = '02:30',
    [string]$Database = 'ClassroomAttention',
    [string]$Server = '.',
    [int]$Keep = 14,
    [string]$SqlUser = '',
    [string]$SqlPassword = ''
)
$ErrorActionPreference = 'Stop'

$runner = Join-Path $PSScriptRoot 'backup-runner.ps1'
if (-not (Test-Path -LiteralPath $runner)) { throw "未找到备份脚本：$runner" }

$argument = "-NoProfile -ExecutionPolicy Bypass -File `"$runner`" -Database `"$Database`" -Server `"$Server`" -Keep $Keep"
if ($SqlUser) {
    # 注意：SQL 密码会保存在计划任务参数中，仅建议在受控服务器上使用
    $argument += " -SqlUser `"$SqlUser`" -SqlPassword `"$SqlPassword`""
}

$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $argument
$trigger = New-ScheduledTaskTrigger -Daily -At $RunAt
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -RunLevel Highest -User 'SYSTEM' -Force | Out-Null

Write-Host "备份计划任务已创建：$TaskName（每天 $RunAt）" -ForegroundColor Green
Write-Host "日志：$(Join-Path (Split-Path -Parent $PSScriptRoot) 'logs\backup.log')"
Write-Host "手动测试：schtasks /Run /TN `"$TaskName`""
