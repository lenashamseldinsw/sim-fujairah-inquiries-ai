# Install a sword-word-builder release as the vendored wheel, and re-export requirements.txt.
#
#     scripts\update_swb.ps1 0.2.5        (from the service folder or anywhere else)
#
# The library's repository is private, so Azure's remote build cannot fetch it. The release
# wheel is committed under vendor\ instead, next to requirements.txt, which installs it by
# path with its hash. This needs the GitHub CLI, logged in with access to the repository,
# and uv. scripts/update_swb.sh does the same on Linux and macOS. Both services carry this
# script unchanged; it acts on the service it sits in.
param([Parameter(Mandatory = $true)][string]$Version)
$ErrorActionPreference = "Stop"

$Repo = "youssefHassanSW/sword-word-builder"

function Fail([string]$Message) {
    [Console]::Error.WriteLine("update_swb: $Message")
    exit 1
}

$Version = $Version -replace '^v', ''
if ($Version -notmatch '^\d+\.\d+\.\d+$') { Fail "'$Version' is not a version like 0.2.5" }

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    Fail "the GitHub CLI (gh) is not installed: https://cli.github.com"
}
& gh auth status *> $null
if ($LASTEXITCODE -ne 0) { Fail "gh is not logged in: run 'gh auth login' first" }
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Fail "uv is not installed: https://docs.astral.sh/uv/"
}

$Project = Split-Path -Parent $PSScriptRoot   # the service folder
$Wheel = "sword_word_builder-$Version-py3-none-any.whl"

# Download next to, not into, vendor\: a failed download leaves the current wheel in place.
$Tmp = Join-Path ([IO.Path]::GetTempPath()) ("update_swb_" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $Tmp | Out-Null
try {
    & gh release download "v$Version" -R $Repo -p "*.whl" -D $Tmp
    if ($LASTEXITCODE -ne 0) { Fail "could not download release v$Version from $Repo" }
    if (-not (Test-Path (Join-Path $Tmp $Wheel))) { Fail "release v$Version has no $Wheel" }

    $Vendor = Join-Path $Project "vendor"
    New-Item -ItemType Directory -Force -Path $Vendor | Out-Null
    Get-ChildItem $Vendor -Filter "sword_word_builder-*.whl" | Remove-Item -Force
    Move-Item (Join-Path $Tmp $Wheel) (Join-Path $Vendor $Wheel)
}
finally {
    Remove-Item -Recurse -Force $Tmp -ErrorAction SilentlyContinue
}

# uv add, then the same command as the header of requirements.txt, from the service folder.
Push-Location $Project
try {
    & uv add "./vendor/$Wheel"
    if ($LASTEXITCODE -ne 0) { Fail "uv add failed" }
    & uv export --extra api --extra azure --no-dev --no-emit-project `
        --format requirements-txt --quiet -o requirements.txt
    if ($LASTEXITCODE -ne 0) { Fail "uv export failed" }
}
finally { Pop-Location }

Write-Output "update_swb: sword-word-builder $Version installed from vendor/$Wheel"
Write-Output "update_swb: run the tests, then commit vendor/, pyproject.toml, uv.lock and requirements.txt"
