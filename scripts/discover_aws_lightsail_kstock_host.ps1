[CmdletBinding()]
param(
    [string]$Region = "ap-northeast-2",

    [string]$AwsProfile = "",

    [string]$NamePattern = "(?i)(kstock|kiwom|ubuntu)",

    [string]$SshUser = "ubuntu",

    [string]$SshKeyPath = "$env:USERPROFILE\.ssh\LightsailDefaultKey-ap-northeast-2.pem",

    [ValidatePattern('^/[A-Za-z0-9._/-]+$')]
    [string]$RemoteProjectRoot = "/home/ubuntu/Kstock",

    [ValidateSet("stage-only", "full")]
    [string]$Mode = "stage-only",

    [ValidatePattern('^refs/heads/[A-Za-z0-9][A-Za-z0-9._/-]*$')]
    [string]$TargetRef = "refs/heads/main",

    [ValidateRange(1, 120)]
    [int]$SshConnectTimeoutSeconds = 15,

    [switch]$RunPreflight
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Get-PropertyString {
    param(
        [Parameter(Mandatory = $true)]
        [object]$InputObject,

        [Parameter(Mandatory = $true)]
        [string]$Name
    )

    $property = $InputObject.PSObject.Properties[$Name]
    if ($null -eq $property -or $null -eq $property.Value) {
        return ""
    }
    return [string]$property.Value
}

function Get-InstanceStateName {
    param(
        [Parameter(Mandatory = $true)]
        [object]$InputObject
    )

    $stateProperty = $InputObject.PSObject.Properties["state"]
    if ($null -eq $stateProperty -or $null -eq $stateProperty.Value) {
        return ""
    }
    return Get-PropertyString -InputObject $stateProperty.Value -Name "name"
}

if ($TargetRef.Contains("..")) {
    throw "TargetRef must not contain path traversal."
}
if ($RemoteProjectRoot -eq "/" -or $RemoteProjectRoot.Contains("..")) {
    throw "RemoteProjectRoot must be an absolute project directory without traversal."
}

$awsPath = (Get-Command aws -ErrorAction Stop).Source
$awsArgs = @(
    "lightsail",
    "get-instances",
    "--region",
    $Region,
    "--output",
    "json"
)
if ($AwsProfile.Trim()) {
    $awsArgs += @("--profile", $AwsProfile.Trim())
}

$raw = & $awsPath @awsArgs
if ($LASTEXITCODE -ne 0) {
    throw "AWS CLI lightsail get-instances failed."
}

$payload = $raw | ConvertFrom-Json
$instances = @($payload.instances)
$candidates = @(
    $instances |
        Where-Object {
            $ip = Get-PropertyString -InputObject $_ -Name "publicIpAddress"
            $name = Get-PropertyString -InputObject $_ -Name "name"
            $blueprint = Get-PropertyString -InputObject $_ -Name "blueprintId"
            $ip.Trim() -and ($name -match $NamePattern -or $blueprint -match "ubuntu")
        } |
        ForEach-Object {
            $ip = Get-PropertyString -InputObject $_ -Name "publicIpAddress"
            [pscustomobject]@{
                name = Get-PropertyString -InputObject $_ -Name "name"
                state = Get-InstanceStateName -InputObject $_
                blueprint = Get-PropertyString -InputObject $_ -Name "blueprintId"
                bundle = Get-PropertyString -InputObject $_ -Name "bundleId"
                public_ip = $ip
                ssh_host = "$SshUser@$ip"
            }
        }
)

if ($candidates.Count -eq 0) {
    Write-Output ([pscustomobject]@{
            status = "no_lightsail_candidates"
            region = $Region
            name_pattern = $NamePattern
            instances_seen = $instances.Count
        })
    exit 2
}

$candidates | Sort-Object name | Write-Output

if (-not $RunPreflight) {
    Write-Output "preflight=skipped"
    exit 0
}

$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$pythonCandidates = @(
    (Join-Path $projectRoot ".venv\Scripts\python.exe"),
    (Join-Path $projectRoot ".venv\bin\python"),
    "python"
)
$python = $null
foreach ($candidate in $pythonCandidates) {
    if ($candidate -eq "python") {
        $resolved = Get-Command python -ErrorAction SilentlyContinue
        if ($resolved) {
            $python = $resolved.Source
            break
        }
    }
    elseif (Test-Path -LiteralPath $candidate) {
        $python = $candidate
        break
    }
}
if (-not $python) {
    throw "Python was not found for AWS release-handoff preflight."
}

$resolvedKey = (Resolve-Path -LiteralPath $SshKeyPath -ErrorAction Stop).Path
$preflightSuccess = $false
foreach ($candidate in ($candidates | Sort-Object name)) {
    Write-Output "preflight_host=$($candidate.ssh_host)"
    & $python (Join-Path $projectRoot "scripts\run_aws_release_handoff.py") `
        --project-root $projectRoot `
        --ssh-host $candidate.ssh_host `
        --ssh-key $resolvedKey `
        --remote-project-root $RemoteProjectRoot `
        --target-ref $TargetRef `
        --mode $Mode `
        --preflight-only `
        --ssh-connect-timeout-seconds $SshConnectTimeoutSeconds
    if ($LASTEXITCODE -eq 0) {
        $preflightSuccess = $true
    }
    else {
        Write-Output "preflight_result=failed host=$($candidate.ssh_host) exit_code=$LASTEXITCODE"
    }
}

if (-not $preflightSuccess) {
    exit 1
}
