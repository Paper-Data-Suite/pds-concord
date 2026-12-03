param(
    [Parameter(Mandatory = $true)]
    [string]$CoreWheel,
    [switch]$AllowDirty,
    [string]$LegacyCoreWheel,
    [switch]$ReuseStaticCaches
)

$arguments = @("scripts/validate_repository.py", "--core-wheel", $CoreWheel)
if ($LegacyCoreWheel) {
    $arguments += @("--legacy-core-wheel", $LegacyCoreWheel)
}
if ($ReuseStaticCaches) {
    $arguments += "--reuse-static-caches"
}
if ($AllowDirty) {
    $arguments += "--allow-dirty"
}
& "$PSScriptRoot\.venv\Scripts\python.exe" @arguments
exit $LASTEXITCODE

