param(
    [string]$ProjectRoot = "",
    [string]$ProjectName = "kiwom-public-web",
    [string]$ProductionBranch = "main",
    [string]$CompatibilityDate = "",
    [string]$CloudflareApiToken = "",
    [switch]$CreateIfMissing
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

    $whoami = $whoamiJson | ConvertFrom-Json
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
    $created = $false

    if ((-not $projectExists) -and $CreateIfMissing.IsPresent) {
        # Equivalent command shape:
        # npx wrangler pages project create <project-name> --production-branch <branch>
        $createArgs = @(
            "wrangler",
            "pages",
            "project",
            "create",
            $ProjectName,
            "--production-branch",
            $ProductionBranch
        )
        if ($CompatibilityDate) {
            $createArgs += @("--compatibility-date", $CompatibilityDate)
        }
        $createCommand = "npx " + ($createArgs -join " ")

        Push-Location $publicWebRoot
        try {
            & cmd.exe /d /c $createCommand
            $createExitCode = if ($null -ne $LASTEXITCODE) { [int]$LASTEXITCODE } else { 0 }
            if ($createExitCode -ne 0) {
                throw "Cloudflare Pages project creation failed. exit_code=$createExitCode"
            }
        } finally {
            Pop-Location
        }

        $created = $true
        $projectExists = $true
    }

    if (-not $projectExists) {
        throw ("Cloudflare Pages project was not found: {0}. Re-run with -CreateIfMissing after Wrangler auth is ready." -f $ProjectName)
    }

    $payload = [ordered]@{
        authenticated = $true
        project_name = $ProjectName
        project_exists = $projectExists
        created = $created
        production_branch = $ProductionBranch
        user_email = [string]$(if ($null -ne $whoami.email) { $whoami.email } else { "" })
        account_count = @($whoami.accounts).Count
        project_count = $projectNames.Count + $(if ($created) { 1 } else { 0 })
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
