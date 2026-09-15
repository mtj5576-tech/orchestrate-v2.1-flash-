Set-Location -LiteralPath $PSScriptRoot
. (Join-Path $PSScriptRoot 'scripts\Resolve-V21FlashDeepSeekPython.ps1')
$env:PYTHONPATH = Join-Path $PSScriptRoot 'src'
$python = Get-V21FlashDeepSeekPython -Root $PSScriptRoot
if (-not $python) {
    & (Join-Path $PSScriptRoot 'bootstrap.ps1') -SkipDoctor
    $python = Get-V21FlashDeepSeekPython -Root $PSScriptRoot
}
if (-not $python) {
    throw 'Python 3.10+ is required. Run bootstrap.ps1 after installing Python.'
}
Invoke-V21FlashDeepSeekPython -Python $python -Arguments (@('-m', 'orchestrate_v21flash_deepseek') + $args)
exit $LASTEXITCODE
