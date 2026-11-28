<#
.SYNOPSIS
    生成「可交付源码包」：自动剔除密钥、日志、模型权重、数据集与开发残留，并在打包后做防泄漏校验。

.DESCRIPTION
    排除策略分三层：
      1) 目录级：.git / .claude / .cursor / 虚拟环境 / node_modules / 训练产物 / 数据集 / 上传图片
      2) 文件级：*.pt / *.onnx / *.log / .env / *.pyc / 压缩包
      3) 打包后校验：扫描 zip 条目，命中 .env、settings.local.json、*.log、*.pt 即报错退出（返回码 1）

.EXAMPLE
    .\package-submission.ps1
    # 产物：dist\课堂专注度-源码包-20261128-2130.zip

.EXAMPLE
    .\package-submission.ps1 -KeepStaging
    # 保留临时目录，便于检查到底打进去了什么
#>
[CmdletBinding()]
param(
    [string]$OutDir = (Join-Path $PSScriptRoot 'dist'),
    [string]$BaseName = '课堂专注度-源码包',
    [switch]$KeepStaging
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot

if (-not (Test-Path $root)) { throw "工作区不存在：$root" }
New-Item -ItemType Directory -Path $OutDir -Force | Out-Null

$stamp = Get-Date -Format 'yyyyMMdd-HHmm'
$zipPath = Join-Path $OutDir "$BaseName-$stamp.zip"
$stage = Join-Path ([System.IO.Path]::GetTempPath()) ("pkg-" + [guid]::NewGuid().ToString('N').Substring(0, 8))

# ---------- 1) 目录级排除（完整路径，避免误伤同名业务目录） ----------
$excludeDirs = @(
    (Join-Path $root '.git'),
    (Join-Path $root '.claude'),
    (Join-Path $root '.cursor'),
    (Join-Path $root '.trae'),
    (Join-Path $root '.worktrees'),
    (Join-Path $root 'backend-env'),
    (Join-Path $root 'node_modules'),
    (Join-Path $root '.pptx_build'),
    (Join-Path $root 'pptx_build'),
    (Join-Path $root '.screenshots'),
    (Join-Path $root 'backup'),
    (Join-Path $root 'cascade_data'),
    (Join-Path $root 'yolov10'),
    (Join-Path $root 'models'),
    (Join-Path $root 'runs'),
    (Join-Path $root 'research paper'),
    (Join-Path $root '.pytest_cache'),
    (Join-Path $root 'classroom-attention-system\models'),
    (Join-Path $root 'classroom-attention-system\frontend\node_modules'),
    (Join-Path $root 'classroom-attention-system\frontend\dist'),
    (Join-Path $root 'classroom-attention-system\backend\runs'),
    (Join-Path $root 'classroom-attention-system\backend\datasets'),
    (Join-Path $root 'classroom-attention-system\backend\uploads'),
    (Join-Path $root 'classroom-attention-system\backend\upload')
) | Where-Object { Test-Path -LiteralPath $_ }

# 目录名级排除（任意层级）
$excludeDirNames = @('__pycache__', '.pytest_cache', 'node_modules', 'venv', '.venv', 'images_unlabeled', 'replay')

# ---------- 2) 文件级排除 ----------
# 注意：不要用 .env.* —— 那会把必须保留的 .env.example 一起排除
$excludeFiles = @(
    '*.pt', '*.onnx', '*.engine', '*.log', '*.pyc', '*.pyo', '*.zip', '*.7z', '*.rar',
    '*.bak', '*.bak-*', '*.tmp', '*.sqlite', '*.db',
    '.env', '.env.local', '.env.production', '.env.development',
    'settings.local.json', 'debug.log', 'desktop.ini', 'Thumbs.db',
    # 与本作品无关、或属内部材料的文件（误入交付包会造成误会）
    '智教云*.docx', '项目内容全景报告.md', '_extract_*.py'
)

# ---------- 3) 暂存 ----------
$xdArgs = @()
foreach ($d in $excludeDirs) { $xdArgs += $d }
$xdArgs += $excludeDirNames

$xfArgs = @()
foreach ($f in $excludeFiles) { $xfArgs += $f }

$robocopyArgs = @(
    $root, $stage, '/E', '/R:1', '/W:1', '/NFL', '/NDL', '/NJH', '/NJS', '/NP',
    '/XD'
) + $xdArgs + @('/XF') + $xfArgs

Write-Host "暂存到：$stage" -ForegroundColor DarkGray
& robocopy @robocopyArgs | Out-Null
$rc = $LASTEXITCODE
if ($rc -ge 8) { throw "robocopy 失败，退出码 $rc" }
Write-Host ("robocopy 退出码 {0}（0–7 为正常）" -f $rc) -ForegroundColor DarkGray

# ---------- 3.5) 额外放行：自训练交付权重（其余 *.pt 仍被排除） ----------
$allowedWeights = @('attention_cls_best.pt', 'behavior_det_best.pt')
$weightRelPaths = @(
    'classroom-attention-system\backend\models\attention_cls_best.pt',
    'classroom-attention-system\backend\models\behavior_det_best.pt'
)
foreach ($rel in $weightRelPaths) {
    $src = Join-Path $root $rel
    if (-not (Test-Path -LiteralPath $src)) {
        Write-Host ("  [警告] 缺少交付权重：{0}" -f $rel) -ForegroundColor Yellow
        continue
    }
    $dst = Join-Path $stage $rel
    New-Item -ItemType Directory -Path (Split-Path -Parent $dst) -Force | Out-Null
    Copy-Item -LiteralPath $src -Destination $dst -Force
    Write-Host ("  额外包含权重：{0}（{1:N1} MB）" -f $rel, ((Get-Item $src).Length / 1MB)) -ForegroundColor DarkGray
}

# ---------- 4) 压缩 ----------
if (Test-Path $zipPath) { Remove-Item -LiteralPath $zipPath -Force }
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zipPath -CompressionLevel Optimal
$zipSize = [math]::Round((Get-Item $zipPath).Length / 1MB, 1)

# ---------- 5) 防泄漏校验 ----------
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [System.IO.Compression.ZipFile]::OpenRead($zipPath)
try {
    $entries = $archive.Entries
    $forbidden = @('.env', 'settings.local.json', 'debug.log')
    $hits = @()
    foreach ($e in $entries) {
        $leaf = [System.IO.Path]::GetFileName($e.FullName)
        if ($forbidden -contains $leaf) { $hits += $e.FullName; continue }
        if ($leaf -match '\.(log|onnx|pyc|sqlite|db)$') { $hits += $e.FullName; continue }
        if ($leaf -match '\.pt$' -and $allowedWeights -notcontains $leaf) { $hits += $e.FullName }
    }
    $fileCount = ($entries | Where-Object { $_.Length -gt 0 }).Count
    $rawMb = [math]::Round((($entries | Measure-Object Length -Sum).Sum) / 1MB, 1)
} finally {
    $archive.Dispose()
}

if ($hits.Count -gt 0) {
    Write-Host "`n[失败] 包内发现应排除的文件：" -ForegroundColor Red
    $hits | Select-Object -First 20 | ForEach-Object { Write-Host "  $_" -ForegroundColor Red }
    if (-not $KeepStaging) { Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue }
    Remove-Item -LiteralPath $zipPath -Force -ErrorAction SilentlyContinue
    throw "已删除不干净的包，请修正排除规则后重试。"
}

if (-not $KeepStaging) { Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue }

Write-Host ""
Write-Host "打包完成" -ForegroundColor Green
Write-Host ("  产物      : {0}" -f $zipPath)
Write-Host ("  文件数    : {0}" -f $fileCount)
Write-Host ("  解压体积  : {0} MB" -f $rawMb)
Write-Host ("  压缩体积  : {0} MB" -f $zipSize)
Write-Host "  校验      : 未发现 .env / *.log / *.onnx；仅放行 2 个自训练权重"
