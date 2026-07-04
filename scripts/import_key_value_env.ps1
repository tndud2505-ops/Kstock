function Import-KeyValueEnvFile {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)]
        [string]$Path,
        [switch]$Quiet,
        [switch]$Required
    )

    if ([string]::IsNullOrWhiteSpace($Path)) {
        if ($Required) {
            throw "env file path is required"
        }
        return $false
    }

    if (-not (Test-Path -LiteralPath $Path)) {
        if ($Required) {
            throw ("env file was not found: {0}" -f $Path)
        }
        return $false
    }

    $resolvedPath = (Resolve-Path -LiteralPath $Path).Path
    foreach ($rawLine in Get-Content -LiteralPath $resolvedPath) {
        $line = $rawLine.Trim()
        if ($line.Length -eq 0 -or $line.StartsWith("#")) {
            continue
        }

        $parts = $line -split "=", 2
        if ($parts.Count -ne 2) {
            continue
        }

        $name = $parts[0].Trim()
        $value = $parts[1].Trim()
        [System.Environment]::SetEnvironmentVariable($name, $value, "Process")
    }

    if (-not $Quiet) {
        Write-Host ("Loaded env file: {0}" -f $resolvedPath)
    }
    return $true
}
