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
    $projects = $projectsJson | ConvertFrom-Json
    $projectNames = @($projects | ForEach-Object { [string]$_.name })
    $projectExists = $projectNames -contains $ProjectName
    $created = $false

    if ((-not $projectExists) -and $CreateIfMissing.IsPresent) {
        # Equivalent Wrangler command:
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
