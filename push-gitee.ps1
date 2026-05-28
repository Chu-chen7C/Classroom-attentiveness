# 推送到 Gitee 备份仓库
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
git push -u gitee main
