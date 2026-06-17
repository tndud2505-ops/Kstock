param()

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$htmlIgnore = @(
  "**/tmp_*.html",
  "**/tmp_browser_profile/**",
  "**/.tmp-edge-*/**",
  "**/docs/official/**",
  "**/third_party/**",
  "**/cache/**",
  "**/output/**"
) -join ","

Push-Location $repoRoot
try {
  & npx htmlhint --config .htmlhintrc --ignore $htmlIgnore KIWOMWEB/index.html project-communication/*.html
  if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
  }
  & npx jscpd --config .jscpd.json .
  if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
  }
} finally {
  Pop-Location
}
