[CmdletBinding()]
param(
    [switch]$SkipPythonInstall,
    [switch]$SkipDoctor
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location -LiteralPath $root
. (Join-Path $root 'scripts\Resolve-V21FlashDeepSeekPython.ps1')

$python = Get-V21FlashDeepSeekPython -Root $root
if (-not $python -and -not $SkipPythonInstall) {
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $winget) {
        throw 'Python 3.10+ was not found and winget is unavailable. Install Python 3.10+ manually, then rerun bootstrap.ps1.'
    }
    Write-Host 'Python 3.10+ not found. Installing Python 3.12 with winget...'
    & $winget.Source install --id Python.Python.3.12 -e --source winget --scope user --silent --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) {
        throw "winget failed to install Python. Exit code: $LASTEXITCODE"
    }
    $python = Get-V21FlashDeepSeekPython -Root $root
}

if (-not $python) {
    throw 'Python 3.10+ is required. Install it and rerun bootstrap.ps1.'
}

$codex = Get-Command codex -ErrorAction SilentlyContinue
if (-not $codex) {
    throw 'Codex CLI was not found on PATH. Install Codex and reopen PowerShell.'
}

$dshDefault = Join-Path $env:APPDATA 'DSH Desktop\host-commands\desktop\bin\dsh.cmd'
$dshCommand = Get-Command dsh.cmd -ErrorAction SilentlyContinue
if (-not (Test-Path -LiteralPath $dshDefault) -and -not $dshCommand) {
    throw 'DeepSeek Harness was not found. Install DSH or update config\agents.json with the correct command path.'
}

$env:PYTHONPATH = Join-Path $root 'src'
Invoke-V21FlashDeepSeekPython -Python $python -Arguments @('-m', 'compileall', '-q', 'src', 'tests') -Check
Invoke-V21FlashDeepSeekPython -Python $python -Arguments @('-m', 'unittest', 'discover', '-s', 'tests', '-v') -Check

if (-not $SkipDoctor) {
    Invoke-V21FlashDeepSeekPython -Python $python -Arguments @('-m', 'orchestrate_v21flash_deepseek', 'doctor') -Check
}

Write-Host ''
Write-Host 'V2.1FlashDeepSeek bootstrap complete.'
Write-Host 'Next command:'
Write-Host '.\run.ps1 discuss --brief-file examples\decision_brief.md --constraints "budget is limited; decide within 7 days"'
