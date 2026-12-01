# 生产模式启动（Windows PowerShell）
# 关闭 debug / reloader，使用 waitress 多线程
$ErrorActionPreference = 'Stop'

$env:FLASK_ENV = 'production'
$env:FLASK_DEBUG = 'false'
$env:HOST = if ($env:HOST) { $env:HOST } else { '0.0.0.0' }
$env:PORT = if ($env:PORT) { $env:PORT } else { '5000' }

Write-Host "启动后端（生产模式） http://$($env:HOST):$($env:PORT)" -ForegroundColor Green
Set-Location $PSScriptRoot
& "D:\专注度\backend-env\Scripts\python.exe" run_production.py
