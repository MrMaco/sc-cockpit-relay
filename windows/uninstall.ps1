# Uninstall SC Cockpit Relay: what Settings, Apps, Uninstall runs (through uninstall.exe, windows/setup.nsi).
# Stops the bridge, the tray icon, the setup window and the panel, removes the start at login and the Start
# menu entries, then the program. Your config.yaml, backups and models stay in the folder.
param([string]$Dir = (Split-Path -Parent $PSScriptRoot))
$ErrorActionPreference = "Continue"
$keep = @("config.yaml", "backups", "models", "uninstall.exe")       # uninstall.exe removes itself afterwards

$install = Join-Path $Dir "install.ps1"
if (Test-Path $install) {
    & powershell.exe -NoProfile -InputFormat None -ExecutionPolicy Bypass -File $install -Off 2>&1 |
        ForEach-Object { Write-Host "$_" }
}
Remove-Item (Join-Path ([Environment]::GetFolderPath("Programs")) "SC Cockpit Relay") -Recurse -Force -ErrorAction SilentlyContinue

# a file can stay locked for a moment after its program stopped: try again a few times
foreach ($try in 1..10) {
    $left = @(Get-ChildItem -LiteralPath $Dir -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -notin $keep })
    if (-not $left) { break }
    $left | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
}
$left = @(Get-ChildItem -LiteralPath $Dir -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -notin $keep })
if ($left) {
    Write-Host "Could not remove: $($left.Name -join ', ') (in use?). Remove them yourself from $Dir."
    exit 1
}
Write-Host "Removed. Kept in $Dir`: $((Get-ChildItem -LiteralPath $Dir -Force | Where-Object { $_.Name -ne 'uninstall.exe' }).Name -join ', ')"
