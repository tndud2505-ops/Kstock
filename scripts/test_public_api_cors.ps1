param(
    [string]$ApiBase = "http://127.0.0.1:8100",
    [string]$Origin = "",
    [string]$Path = "/health"
)

$ErrorActionPreference = "Stop"

if (-not $Origin) {
    throw "Origin is required. Example: -Origin https://kiwom-public-web.pages.dev"
}

$base = $ApiBase.TrimEnd("/")
$suffix = if ($Path.StartsWith("/")) { $Path } else { "/$Path" }
$url = "$base$suffix"

$headers = @{
    Origin = $Origin
    "Access-Control-Request-Method" = "GET"
}

$response = Invoke-WebRequest -Uri $url -Method Options -Headers $headers -UseBasicParsing
$allowedOrigin = [string]$response.Headers["Access-Control-Allow-Origin"]
$allowedMethods = [string]$response.Headers["Access-Control-Allow-Methods"]

[pscustomobject]@{
    Url = $url
    Origin = $Origin
    StatusCode = $response.StatusCode
    AccessControlAllowOrigin = $allowedOrigin
    AccessControlAllowMethods = $allowedMethods
    OriginMatched = ($allowedOrigin -eq "*" -or $allowedOrigin -eq $Origin)
} | ConvertTo-Json -Depth 4
