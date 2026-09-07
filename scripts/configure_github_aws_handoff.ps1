[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^(?:[A-Za-z0-9._-]+@)?[A-Za-z0-9.-]+$')]
    [string]$SshHost,

    [Parameter(Mandatory = $true)]
    [string]$SshKeyPath,

    [ValidateSet("stage-only", "full")]
    [string]$Mode = "stage-only",

    [ValidatePattern('^/[A-Za-z0-9._/-]+$')]
    [string]$RemoteProjectRoot = "/home/ubuntu/Kstock",

    [switch]$EnableAutoHandoff,

    [string]$ConfirmProductionHandoff = "",

    [string]$Repository = "",

    [switch]$RunPreflight
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

function Invoke-GitHubCli {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )

    $display = "gh " + ($Arguments -join " ")
    if ($PSCmdlet.ShouldProcess($display, "run")) {
        & $script:GhPath @Arguments
        if ($LASTEXITCODE -ne 0) {
            throw "GitHub CLI command failed: $display"
        }
    }
}

if ($RemoteProjectRoot -eq "/" -or $RemoteProjectRoot.Contains("..")) {
    throw "RemoteProjectRoot must be an absolute project directory without traversal."
}

if ($EnableAutoHandoff -and $ConfirmProductionHandoff -ne "KSTOCK_AWS_HANDOFF") {
    throw "EnableAutoHandoff requires -ConfirmProductionHandoff KSTOCK_AWS_HANDOFF."
}

$script:GhPath = (Get-Command gh -ErrorAction Stop).Source
$resolvedKeyPath = (Resolve-Path -LiteralPath $SshKeyPath -ErrorAction Stop).Path
$keyItem = Get-Item -LiteralPath $resolvedKeyPath -ErrorAction Stop
if ($keyItem.PSIsContainer) {
    throw "SshKeyPath must point to a private-key file."
}

$repoArgs = @()
if ($Repository.Trim()) {
    $repoArgs = @("--repo", $Repository.Trim())
}

Invoke-GitHubCli -Arguments @("auth", "status", "--hostname", "github.com")
Invoke-GitHubCli -Arguments (@("secret", "set", "KSTOCK_AWS_SSH_HOST", "--body", $SshHost) + $repoArgs)
Invoke-GitHubCli -Arguments (@("secret", "set", "KSTOCK_AWS_SSH_KEY", "--body-file", $resolvedKeyPath) + $repoArgs)
Invoke-GitHubCli -Arguments (@("variable", "set", "KSTOCK_AWS_REMOTE_PROJECT_ROOT", "--body", $RemoteProjectRoot) + $repoArgs)

if ($EnableAutoHandoff) {
    Invoke-GitHubCli -Arguments (@("variable", "set", "KSTOCK_AWS_AUTO_HANDOFF", "--body", "1") + $repoArgs)
    Invoke-GitHubCli -Arguments (@("variable", "set", "KSTOCK_AWS_AUTO_HANDOFF_CONFIRM", "--body", "KSTOCK_AWS_HANDOFF") + $repoArgs)
    Invoke-GitHubCli -Arguments (@("variable", "set", "KSTOCK_AWS_AUTO_HANDOFF_MODE", "--body", $Mode) + $repoArgs)
}
else {
    Invoke-GitHubCli -Arguments (@("variable", "set", "KSTOCK_AWS_AUTO_HANDOFF", "--body", "0") + $repoArgs)
    Invoke-GitHubCli -Arguments (@("variable", "set", "KSTOCK_AWS_AUTO_HANDOFF_CONFIRM", "--body", "DISABLED") + $repoArgs)
    Invoke-GitHubCli -Arguments (@("variable", "set", "KSTOCK_AWS_AUTO_HANDOFF_MODE", "--body", $Mode) + $repoArgs)
}

if ($RunPreflight) {
    Invoke-GitHubCli -Arguments (@(
            "workflow",
            "run",
            "aws-release-handoff.yml",
            "--ref",
            "main",
            "-f",
            "preflight_only=true",
            "-f",
            "mode=$Mode",
            "-f",
            "target_ref=refs/heads/main",
            "-f",
            "ssh_connect_timeout_seconds=15"
        ) + $repoArgs)
}

Write-Host "configured_github_aws_handoff=true"
Write-Host "auto_handoff_enabled=$([int][bool]$EnableAutoHandoff)"
Write-Host "mode=$Mode"
Write-Host "run_preflight=$([int][bool]$RunPreflight)"
