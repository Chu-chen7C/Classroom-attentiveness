# 本地 CI：后端全量单测 + 前端类型检查与构建
# 用法：powershell -ExecutionPolicy Bypass -File scripts\ci.ps1
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$python = if ($env:DSH_PYTHON) { $env:DSH_PYTHON } else { 'python' }

Write-Host '== 1/3 后端单元测试 ==' -ForegroundColor Cyan
Push-Location $backend
try {
    & $python -m pytest tests -q -p no:cacheprovider
    if ($LASTEXITCODE -ne 0) { throw "pytest 失败（exit $LASTEXITCODE）" }
} finally {
    Pop-Location
}

Write-Host '== 2/3 前端类型检查 ==' -ForegroundColor Cyan
Push-Location $frontend
try {
    & npx tsc --noEmit
    if ($LASTEXITCODE -ne 0) { throw "tsc 失败（exit $LASTEXITCODE）" }
} finally {
    Pop-Location
}

Write-Host '== 3/3 前端构建 ==' -ForegroundColor Cyan
Push-Location $frontend
try {
    & npm run build
    if ($LASTEXITCODE -ne 0) { throw "build 失败（exit $LASTEXITCODE）" }
} finally {
    Pop-Location
}

Write-Host 'CI 全部通过。' -ForegroundColor Green
