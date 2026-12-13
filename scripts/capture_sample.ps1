$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$DocsDir = Join-Path $RepoRoot "docs"
$OutFile = Join-Path $DocsDir "sample-output.txt"

New-Item -ItemType Directory -Force -Path $DocsDir | Out-Null

$VenvExe = Join-Path $RepoRoot ".venv\Scripts\netdiag.exe"
if (Get-Command netdiag -ErrorAction SilentlyContinue) {
    $NetdiagBin = "netdiag"
} elseif (Test-Path $VenvExe) {
    $NetdiagBin = $VenvExe
} else {
    Write-Error "netdiag executable not found. Activate your virtualenv or install netdiag."
    exit 1
}

$prevEncoding = [Console]::OutputEncoding
$prevColumns = $env:COLUMNS
try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $env:COLUMNS = "100"
    $output = & $NetdiagBin --verbose 2>&1 | Out-String
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($OutFile, $output, $utf8NoBom)
    Write-Host "Saved sample output to $OutFile"
} finally {
    [Console]::OutputEncoding = $prevEncoding
    $env:COLUMNS = $prevColumns
}
