param(
    [string]$ProjectRoot = "",
    [string]$ProjectName = "kiwom-public-web",
    [string]$CloudflareApiToken = ""
)

$ErrorActionPreference = "Stop"

if (-not $ProjectRoot) {
    $ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
} else {
    $ProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
}

$publicWebRoot = Join-Path $ProjectRoot "public-web"
if (-not (Test-Path -LiteralPath (Join-Path $publicWebRoot "package.json"))) {
    throw "public-web package.json was not found: $publicWebRoot"
}

function Convert-WranglerProjectList {
    param(
        [Parameter(Mandatory = $true)]
        [object]$RawOutput
    )

    $text = (($RawOutput | Out-String).Trim())
    if (-not $text) {
        return @()
    }

    try {
        $jsonParsed = $text | ConvertFrom-Json -ErrorAction Stop
        return @($jsonParsed)
    } catch {
        $projects = @()
        $boxSeparator = [string][char]0x2502
        foreach ($line in ($text -split "`r?`n")) {
            $normalizedLine = $line.Replace($boxSeparator, "|")
            if ($normalizedLine -notlike "*|*") {
                continue
            }

            $parts = @($normalizedLine.Split("|") | ForEach-Object { $_.Trim() })
            if ($parts.Count -lt 3) {
                continue
            }

            $name = $parts[1]
            if ($name -and $name -ne "Project Name" -and $name -notmatch "^[\-]+$") {
                $projects += [pscustomobject]@{ name = $name }
            }
        }

        return @($projects)
    }
}

function ConvertFrom-MixedJsonOutput {
    param(
        [Parameter(Mandatory = $true)]
        [object]$RawOutput,
        [Parameter(Mandatory = $true)]
        [string]$Label
    )

    $text = (($RawOutput | Out-String).Trim())
    if (-not $text) {
        throw "$Label returned empty output"
    }

    try {
        return ($text | ConvertFrom-Json -ErrorAction Stop)
    } catch {
        $objectIndex = $text.IndexOf("{")
        $arrayIndex = $text.IndexOf("[")
        $jsonStart = -1
        if ($objectIndex -ge 0 -and $arrayIndex -ge 0) {
            $jsonStart = [Math]::Min($objectIndex, $arrayIndex)
        } elseif ($objectIndex -ge 0) {
            $jsonStart = $objectIndex
        } elseif ($arrayIndex -ge 0) {
            $jsonStart = $arrayIndex
        }

        if ($jsonStart -lt 0) {
            throw "$Label did not contain JSON output"
        }

        $jsonText = $text.Substring($jsonStart).Trim()
        return ($jsonText | ConvertFrom-Json -ErrorAction Stop)
    }
}

$tokenWasSet = $false
$previousToken = $null
if ($CloudflareApiToken) {
    $previousToken = $env:CLOUDFLARE_API_TOKEN
    $env:CLOUDFLARE_API_TOKEN = $CloudflareApiToken
    $tokenWasSet = $true
}

try {
    Push-Location $publicWebRoot
    try {
        $whoamiJson = & cmd.exe /d /c "npx wrangler whoami --json 2>&1"
        $whoamiExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        if ($whoamiExitCode -ne 0) {
            $detail = (($whoamiJson | Out-String).Trim())
            throw ("Wrangler authentication check failed. Run npx wrangler login or pass -CloudflareApiToken. exit_code={0}. {1}" -f $whoamiExitCode, $detail)
        }

        $projectsJson = & cmd.exe /d /c "npx wrangler pages project list --json 2>&1"
        $projectsExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
        if ($projectsExitCode -ne 0) {
            $detail = (($projectsJson | Out-String).Trim())
            throw ("Wrangler Pages project list failed. exit_code={0}. {1}" -f $projectsExitCode, $detail)
        }
    } finally {
        Pop-Location
    }

    $whoami = ConvertFrom-MixedJsonOutput -RawOutput $whoamiJson -Label "Wrangler authentication check"
    $projects = Convert-WranglerProjectList -RawOutput $projectsJson
    $projectNames = @(
        $projects | ForEach-Object {
            if ($null -ne $_.name) {
                return [string]$_.name
            }
            if ($null -ne $_.'Project Name') {
                return [string]$_.'Project Name'
            }
            return ""
        }
    )
    $projectExists = $projectNames -contains $ProjectName
    if (-not $projectExists) {
        throw ("Cloudflare Pages project was not found: {0}" -f $ProjectName)
    }

    $payload = [ordered]@{
        authenticated = $true
        project_name = $ProjectName
        project_exists = $projectExists
        user_email = [string]$(if ($null -ne $whoami.email) { $whoami.email } else { "" })
        account_count = @($whoami.accounts).Count
        project_count = $projectNames.Count
    }
    $payload | ConvertTo-Json -Depth 4
} finally {
    if ($tokenWasSet) {
        if ($null -eq $previousToken) {
            Remove-Item Env:CLOUDFLARE_API_TOKEN -ErrorAction SilentlyContinue
        } else {
            $env:CLOUDFLARE_API_TOKEN = $previousToken
        }
    }
}
