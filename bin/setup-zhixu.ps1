﻿# bin\setup-zhixu.ps1 — 安装知序命令
# 将仓库的 bin 目录加入用户 PATH，并检查 zhixu 命令。
# 在仓库根运行 powershell -ExecutionPolicy Bypass -File .\bin\setup-zhixu.ps1
# 完成后新开终端执行 `zhixu init` 初始化项目。

$ErrorActionPreference = 'Stop'
$binDir = (Resolve-Path -LiteralPath $PSScriptRoot).Path

Write-Host "知序安装"
Write-Host "  1. 加入用户 PATH: $binDir"

$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if ($userPath -and ($userPath -split ';') -contains $binDir) {
  Write-Host "     bin 已在 PATH（跳过）"
} else {
  $newPath = if ($userPath) { "$userPath;$binDir" } else { $binDir }
  [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
  Write-Host "     已加入（新终端生效）"
}

Write-Host "  2. 当前会话 PATH + 自检"
$env:PATH = "$binDir;" + $env:PATH
try {
  $out = & "$binDir\zhixu.cmd" --help 2>&1 | Select-Object -First 2
  if ($LASTEXITCODE -ne 0) { throw ($out -join [Environment]::NewLine) }
  Write-Host "     zhixu CLI 可用 $out"
} catch {
  Write-Host "     zhixu CLI 自检失败 $_"
  Write-Host "     请确认 python 在 PATH 且已 pip install pyyaml"
  exit 1
}

Write-Host "`n完成。新开终端后即可在任意项目："
Write-Host "  zhixu init                # 初始化当前项目（.zhixu + .opencode 注入）"
Write-Host '  zhixu task "开发任务" --project X   # 编排任务（带记忆开工）'
Write-Host "  zhixu settle / confirm    # 收工沉淀 / 人工确认写入"
