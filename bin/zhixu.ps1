# zhixu\bin\zhixu.ps1 — 编排 CLI 薄壳（M5b 后真实调用入口）
# 用法：zhixu.ps1 task "重构记忆模块" --project X
#       zhixu.ps1 inject --dir <project>
# 复用 zhixu-env.ps1 解析环境（PyModule = lib/python，含 zhixu 编排包与 zhixu_memory）。

param(
  [Parameter(ValueFromRemainingArguments = $true)]
  [string[]]$ZhixuArgs
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\lib\zhixu-env.ps1')

if (-not $Zhixu.PythonExe) {
  throw 'zhixu 未找到可用 python（需要 PyYAML）：设置环境变量 ZHIXU_PYTHON，或 pip install pyyaml'
}
if ($Zhixu.ProjectRoot) { Set-Location $Zhixu.ProjectRoot }
$env:PYTHONPATH = $Zhixu.PyModule

& $Zhixu.PythonExe -m zhixu @ZhixuArgs
exit $LASTEXITCODE
