<#
.SYNOPSIS
    清理仓库开发残留（调试日志、空目录/空仓库、已合并的旧 worktree），可选清理训练中间权重。

.DESCRIPTION
    默认只做「预演」（列出将要删除的内容与体积，不删任何东西）。
    确认无误后加 -Apply 真正执行。

    安全设计：
      - 所有目标路径必须位于本脚本所在目录之内，否则直接拒绝；
      - worktree 只有在分支已并入 main 时才允许移除；
      - 训练权重默认不动，需显式加 -IncludeWeights，且保留 best.pt。

.EXAMPLE
    .\cleanup-junk.ps1
    # 预演：显示 ~260 MB 可回收

.EXAMPLE
    .\cleanup-junk.ps1 -Apply
    # 真正删除

.NOTES
    本文件必须保存为 UTF-8 with BOM，否则 Windows PowerShell 5.1 会按 ANSI 读取导致中文乱码/语法错误。
#>
[CmdletBinding()]
param(
    [switch]$Apply,
    [switch]$IncludeWeights
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$mode = if ($Apply) { '执行' } else { '预演（不删除，加 -Apply 才执行）' }

function Get-DirSizeMb {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) { return 0 }
    $sum = (Get-ChildItem -LiteralPath $Path -Recurse -File -Force -ErrorAction SilentlyContinue |
            Measure-Object Length -Sum).Sum
    if ($null -eq $sum) { return 0 }
    return [math]::Round($sum / 1MB, 1)
}

function Assert-InsideRoot {
    param([string]$Path)
    $full = [System.IO.Path]::GetFullPath($Path)
    $rootFull = [System.IO.Path]::GetFullPath($root).TrimEnd('\') + '\'
    if (-not $full.StartsWith($rootFull, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "拒绝操作工作区之外的路径：$full"
    }
    return $full
}

Write-Host "模式：$mode" -ForegroundColor Cyan
Write-Host "工作区：$root`n"

$totalMb = 0

# ---------- 1) 调试日志 ----------
$logs = @()
$logs += Get-ChildItem -LiteralPath $root -Filter 'debug-*.log' -File -ErrorAction SilentlyContinue
if (Test-Path -LiteralPath (Join-Path $root '.cursor')) {
    $logs += Get-ChildItem -LiteralPath (Join-Path $root '.cursor') -Filter '*.log' -File -ErrorAction SilentlyContinue
}
if ($logs.Count -gt 0) {
    $mb = [math]::Round((($logs | Measure-Object Length -Sum).Sum) / 1MB, 1)
    $totalMb += $mb
    Write-Host ("[1] 调试日志：{0} 个文件，{1} MB" -f $logs.Count, $mb) -ForegroundColor Yellow
    if ($Apply) {
        foreach ($f in $logs) {
            $p = Assert-InsideRoot $f.FullName
            Remove-Item -LiteralPath $p -Force
        }
        Write-Host "    已删除" -ForegroundColor Green
    }
} else {
    Write-Host "[1] 调试日志：无" -ForegroundColor DarkGray
}

# ---------- 2) 空目录 / 误建的空仓库 ----------
$emptyTargets = @(
    (Join-Path $root '课堂专注度'),
    (Join-Path $root 'runs\detect\val')
) | Where-Object { Test-Path -LiteralPath $_ }

foreach ($t in $emptyTargets) {
    $mb = Get-DirSizeMb $t
    $totalMb += $mb
    Write-Host ("[2] 空目录/空仓库：{0}（{1} MB）" -f $t.Replace($root + '\', ''), $mb) -ForegroundColor Yellow
    if ($Apply) {
        $p = Assert-InsideRoot $t
        Remove-Item -LiteralPath $p -Recurse -Force
        Write-Host "    已删除" -ForegroundColor Green
    }
}

# ---------- 3) 已合并的旧 worktree ----------
$wtPath = Join-Path $root '.worktrees\enroll-contract'
if (Test-Path -LiteralPath $wtPath) {
    $mb = Get-DirSizeMb $wtPath
    $branch = (& git -C $wtPath rev-parse --abbrev-ref HEAD 2>$null)
    $merged = (& git -C $root branch --merged main --list $branch 2>$null)
    if ($branch -and $merged) {
        $totalMb += $mb
        Write-Host ("[3] 已合并 worktree：{0}（分支 {1}，{2} MB）" -f $wtPath.Replace($root + '\', ''), $branch, $mb) -ForegroundColor Yellow
        if ($Apply) {
            $p = Assert-InsideRoot $wtPath
            & git -C $root worktree remove --force $p
            Write-Host "    已移除（可用 git worktree add 恢复）" -ForegroundColor Green
        }
    } else {
        Write-Host ("[3] worktree 分支未确认已合并，跳过：{0}" -f $wtPath) -ForegroundColor DarkYellow
    }
} else {
    Write-Host "[3] worktree：无" -ForegroundColor DarkGray
}

# ---------- 4) 训练中间权重（可选，保留 best.pt） ----------
if ($IncludeWeights) {
    $runsDir = Join-Path $root 'classroom-attention-system\backend\runs'
    if (Test-Path -LiteralPath $runsDir) {
        $w = Get-ChildItem -LiteralPath $runsDir -Recurse -File -Filter '*.pt' -ErrorAction SilentlyContinue |
             Where-Object { $_.Name -ne 'best.pt' }
        if ($w.Count -gt 0) {
            $mb = [math]::Round((($w | Measure-Object Length -Sum).Sum) / 1MB, 1)
            $totalMb += $mb
            Write-Host ("[4] 训练中间权重：{0} 个 .pt（保留 best.pt），{1} MB" -f $w.Count, $mb) -ForegroundColor Yellow
            if ($Apply) {
                foreach ($f in $w) { Remove-Item -LiteralPath (Assert-InsideRoot $f.FullName) -Force }
                Write-Host "    已删除" -ForegroundColor Green
            }
        }
    }
} else {
    Write-Host "[4] 训练权重：跳过（加 -IncludeWeights 才处理，且保留 best.pt）" -ForegroundColor DarkGray
}

# ---------- 5) .git 压缩建议 ----------
Write-Host ("`n合计可回收：约 {0} MB" -f $totalMb) -ForegroundColor Cyan
Write-Host "另建议：git gc --aggressive --prune=now   # 压缩 165 MB 的 .git（不影响提交历史）" -ForegroundColor DarkGray
if (-not $Apply) { Write-Host "`n以上为预演，未删除任何文件。" -ForegroundColor Cyan }
