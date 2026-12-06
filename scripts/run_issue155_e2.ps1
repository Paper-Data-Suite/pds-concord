param(
    [string]$ExpectedCommit,
    [string]$Fixture = "",
    [string]$WheelDirectory = (Join-Path $HOME "Downloads")
)

$ErrorActionPreference = "Stop"
function Check([string]$Operation) {
    if ($LASTEXITCODE -ne 0) { throw "$Operation failed." }
}

$repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $repo
if ((git branch --show-current).Trim() -ne "155-automated-teacher-menu-qualification") {
    throw "Unexpected branch."
}
$commit = (git rev-parse HEAD).Trim()
Check "Read commit"
if (-not $ExpectedCommit -or $commit -ne $ExpectedCommit) {
    throw "Candidate mismatch."
}
$tree = (git rev-parse "HEAD^{tree}").Trim()
Check "Read tree"
if (@(git status --porcelain --untracked-files=all).Count -ne 0) {
    throw "Working tree is not clean."
}
$python = Join-Path $repo ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) { throw "Local development venv is missing." }

if (-not $Fixture) {
    $pytestRoot = Join-Path ([System.IO.Path]::GetTempPath()) "pytest-of-$env:USERNAME"
    $retained = @(
        Get-ChildItem -LiteralPath $pytestRoot -Directory |
            Where-Object { $_.Name -match '^pytest-\d+$' } |
            Sort-Object { [int]($_.Name -replace '^pytest-', '') } -Descending |
            ForEach-Object {
                Get-ChildItem -LiteralPath $_.FullName -Directory |
                    Where-Object { $_.Name -like 'test_real_create_cancel_copy_r*' } |
                    ForEach-Object {
                        Join-Path $_.FullName "issue140_disposable_workspace"
                    } |
                    Where-Object { Test-Path -LiteralPath $_ -PathType Container }
            }
    )
    if ($retained.Count -eq 0) {
        throw "No retained E1b fixture. Supply -Fixture with its synthetic pytest path."
    }
    $Fixture = $retained[0]
}
$Fixture = (Resolve-Path -LiteralPath $Fixture).Path
$run = Join-Path $env:LOCALAPPDATA (
    "PDS-Acceptance\Issue155\E2-" + (Get-Date -Format "yyyyMMdd-HHmmss")
)
if (Test-Path -LiteralPath $run) { throw "Receipt directory already exists." }
New-Item -ItemType Directory -Path $run | Out-Null
$wheels = Join-Path $run "wheels"
$source = Join-Path $run "candidate-source"
New-Item -ItemType Directory -Path $wheels | Out-Null
Write-Host "Retained synthetic fixture: $Fixture"
Write-Host "Isolated evidence directory: $run"

function ReleasedWheel([string]$Name, [string]$Url, [string]$Sha) {
    $target = Join-Path $wheels $Name
    $cached = Join-Path $WheelDirectory $Name
    if (Test-Path -LiteralPath $cached) {
        Copy-Item -LiteralPath $cached -Destination $target
    } else {
        Invoke-WebRequest -Uri $Url -OutFile $target
    }
    if ((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLower() -ne $Sha) {
        throw "Authenticated wheel hash mismatch: $Name"
    }
    return $target
}

$core = ReleasedWheel "pds_core-0.6.7-py3-none-any.whl" `
    "https://github.com/Paper-Data-Suite/pds-core/releases/download/v0.6.7/pds_core-0.6.7-py3-none-any.whl" `
    "f2e6cc3ce38683a9eb574782a6f61369be0f237ed4d19dd3e6a3fd55596dd0dd"
$meridian = ReleasedWheel "pds_meridian-0.4.3-py3-none-any.whl" `
    "https://github.com/Paper-Data-Suite/pds-meridian/releases/download/v0.4.3/pds_meridian-0.4.3-py3-none-any.whl" `
    "4ce73b90202e626f7772b77bdad7a63c1ba1b27709d51d2bebb41b0aaf9f2fed"

# Build only from the exact committed tree, outside the working checkout.
$archive = Join-Path $run "candidate.zip"
git archive --format=zip "--output=$archive" HEAD
Check "Archive candidate"
Expand-Archive -LiteralPath $archive -DestinationPath $source
& $python -m pip wheel --no-deps --wheel-dir $wheels $source
Check "Build candidate wheel"
$built = @(Get-ChildItem -LiteralPath $wheels -Filter "pds_concord-*.whl")
if ($built.Count -ne 1) { throw "Expected exactly one Concord wheel." }
$concord = $built[0].FullName

& $python -m venv (Join-Path $run "venv")
Check "Create isolated venv"
$installed = Join-Path $run "venv\Scripts\python.exe"
& $installed -m pip install $core $meridian $concord
Check "Install exact wheel inputs"
& $installed -m pip check
Check "Dependency check"

$probe = Join-Path $run "issue155_meridian_consumer.py"
Copy-Item -LiteralPath (Join-Path $source "tests\issue155_meridian_consumer.py") -Destination $probe
$profile = Join-Path $run "isolated-profile"
$names = @("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME",
           "PDS_WORKSPACE_ROOT", "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP")
$prior = @{}
foreach ($name in $names) {
    $prior[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}
Push-Location $run
try {
    foreach ($name in @("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME")) {
        [Environment]::SetEnvironmentVariable($name, $profile, "Process")
    }
    $env:PDS_WORKSPACE_ROOT = Join-Path $run "workspace"
    foreach ($name in @("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP")) {
        [Environment]::SetEnvironmentVariable($name, $null, "Process")
    }
    & $installed -I $probe $Fixture $run --commit $commit --tree $tree `
        --wheels $core $meridian $concord
    Check "Installed consumer qualification"
} finally {
    foreach ($name in $names) {
        [Environment]::SetEnvironmentVariable($name, $prior[$name], "Process")
    }
    Pop-Location
}
if (@(git status --porcelain --untracked-files=all).Count -ne 0) {
    throw "Working tree changed."
}
Write-Host "Receipt: $(Join-Path $run 'e2-receipt.json')"
