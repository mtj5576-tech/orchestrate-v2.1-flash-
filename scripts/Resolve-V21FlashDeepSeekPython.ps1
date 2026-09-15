function Get-V21FlashDeepSeekPython {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)]
        [string]$Root
    )

    $candidates = New-Object System.Collections.Generic.List[object]
    $venvPython = Join-Path $Root '.venv\Scripts\python.exe'
    if (Test-Path -LiteralPath $venvPython) {
        $candidates.Add([pscustomobject]@{ FilePath = $venvPython; Prefix = @() })
    }

    $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
    if ($pythonCommand) {
        $candidates.Add([pscustomobject]@{ FilePath = $pythonCommand.Source; Prefix = @() })
    }

    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        $candidates.Add([pscustomobject]@{ FilePath = $pyLauncher.Source; Prefix = @('-3') })
    }

    $localPythonRoot = Join-Path $env:LOCALAPPDATA 'Programs\Python'
    if (Test-Path -LiteralPath $localPythonRoot) {
        Get-ChildItem -LiteralPath $localPythonRoot -Directory -Filter 'Python*' |
            Sort-Object Name -Descending |
            ForEach-Object {
                $candidate = Join-Path $_.FullName 'python.exe'
                if (Test-Path -LiteralPath $candidate) {
                    $candidates.Add([pscustomobject]@{ FilePath = $candidate; Prefix = @() })
                }
            }
    }

    foreach ($candidate in $candidates) {
        try {
            $probeArguments = @($candidate.Prefix) + @(
                '-c',
                'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'
            )
            & $candidate.FilePath @probeArguments 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) {
                return $candidate
            }
        }
        catch {
            continue
        }
    }

    return $null
}

function Invoke-V21FlashDeepSeekPython {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)]
        [pscustomobject]$Python,

        [Parameter(Mandatory = $true)]
        [string[]]$Arguments,

        [switch]$Check
    )

    $effectiveArguments = @($Python.Prefix) + $Arguments
    & $Python.FilePath @effectiveArguments
    if ($Check -and $LASTEXITCODE -ne 0) {
        throw "Python command failed with exit code $LASTEXITCODE"
    }
}
