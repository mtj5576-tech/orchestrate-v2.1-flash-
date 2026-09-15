[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location -LiteralPath $root
. (Join-Path $root 'scripts\Resolve-V21FlashDeepSeekPython.ps1')

$python = Get-V21FlashDeepSeekPython -Root $root
if (-not $python) {
    throw 'Python 3.10+ is required. Run bootstrap.ps1 first.'
}
$env:PYTHONPATH = Join-Path $root 'src'

Invoke-V21FlashDeepSeekPython -Python $python -Arguments @('-m', 'compileall', '-q', 'src', 'tests') -Check
Invoke-V21FlashDeepSeekPython -Python $python -Arguments @('-m', 'unittest', 'discover', '-s', 'tests', '-v') -Check
Invoke-V21FlashDeepSeekPython -Python $python -Arguments @('-m', 'orchestrate_v21flash_deepseek', 'run-plan', 'examples\quick_plan.json', '--mock', '--force') -Check
Invoke-V21FlashDeepSeekPython -Python $python -Arguments @('-m', 'orchestrate_v21flash_deepseek', 'discuss', '--brief-file', 'examples\decision_brief.md', '--constraints', 'budget is limited; one operator; decide within 7 days', '--mock') -Check
