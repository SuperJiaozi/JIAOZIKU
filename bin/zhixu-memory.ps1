# zhixu\bin\zhixu-memory.ps1 — 薄记忆命令（v3.1 自包含）
# 用法：zhixu-memory.ps1 memory view
#       zhixu-memory.ps1 memory add memory://session/<stage>-<task>/short --conclusion "..." --task T1
# 在 ProjectRoot 下执行 `python -m zhixu_memory`，PYTHONPATH 指向本仓/部署版 zhixu_memory 模块。
# 不再解析 at 二进制：知序 记忆引擎已内迁 zhixu_memory（记忆语义与 AT 完全一致）。

param(
  [Parameter(ValueFromRemainingArguments = $true)]
  [string[]]$MemoryArgs
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\lib\zhixu-env.ps1')

if (-not $Zhixu.PythonExe) {
  throw 'zhixu-memory 未找到可用 python（需要 PyYAML）：设置环境变量 ZHIXU_PYTHON，或 pip install pyyaml'
}
if ($Zhixu.ProjectRoot) { Set-Location $Zhixu.ProjectRoot }
$env:PYTHONPATH = $Zhixu.PyModule

& $Zhixu.PythonExe -m zhixu_memory @MemoryArgs
exit $LASTEXITCODE
