# SC Cockpit Relay: install or update on Windows 10/11. The simple way is SC-Cockpit-Relay-Setup.exe (windows/),
# which downloads the newest version and runs this. By hand, in PowerShell, from the project folder:
#
#   powershell -ExecutionPolicy Bypass -File install.ps1               everything; opens the setup window at the end
#   powershell -ExecutionPolicy Bypass -File install.ps1 -NoSetup      the same, without opening the setup window
#   powershell -ExecutionPolicy Bypass -File install.ps1 -NoAutostart  no start at login
#   powershell -ExecutionPolicy Bypass -File install.ps1 -Off          stop starting at login, stop bridge and icon
#
# Python: uv (astral.sh, into %USERPROFILE%\.local\bin, no administrator) makes .venv with Python 3.12 or newer
# and fetches that Python itself when there is none. A .venv that already has Python 3.12+ stays.
# Start menu: "SC Cockpit Relay" with the setup window, the panel, the keybinds window and the tray icon.
# At login (Startup folder): the bridge and the tray icon, both without a console window.
# vJoy (the touch strips as axes) is installed separately: see README.md, "On Windows".
# NOT TESTED on a real Windows PC yet: see TESTING-WINDOWS.md.
param([switch]$Off, [switch]$NoSetup, [switch]$NoAutostart)
$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$venv = Join-Path $here ".venv"
$py = Join-Path $venv "Scripts\python.exe"
$pyw = Join-Path $venv "Scripts\pythonw.exe"
$startup = [Environment]::GetFolderPath("Startup")
$menu = Join-Path ([Environment]::GetFolderPath("Programs")) "SC Cockpit Relay"
$bridgeLink = Join-Path $startup "SC Cockpit Relay bridge.lnk"
$trayLink = Join-Path $startup "SC Cockpit Relay tray.lnk"

function Say($text) { Write-Host ""; Write-Host "== $text" }

# Programs such as uv run with "Continue" and their lines shown as plain text: uv writes its progress to the
# error output, and when this script's own output goes to another program (the setup program, a log) Windows
# PowerShell turns those lines into errors, which with "Stop" end the script. $LASTEXITCODE says if it worked.

function Stop-Ours($pattern) {
    # and wait until they are gone: the port and the files are free again (a new bridge, or the uninstaller)
    $ours = @(Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -match $pattern })
    $ours | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    if ($ours) { Wait-Process -Id ($ours.ProcessId) -Timeout 10 -ErrorAction SilentlyContinue }
}

function Make-Link($path, $arguments, $description) {
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($path)
    $link.TargetPath = $pyw
    $link.Arguments = $arguments
    $link.WorkingDirectory = $here
    $link.Description = $description
    $link.Save()
}

if ($Off) {
    Remove-Item $bridgeLink, $trayLink -ErrorAction SilentlyContinue
    Stop-Ours '-m bridge(\.\w+)?(\s|$)'              # the setup window and the panel too
    Say "Off: the bridge and the tray icon no longer start at login. The Start menu entries stay."
    exit 0
}

# 1. uv
$uv = (Get-Command uv -ErrorAction SilentlyContinue).Source
if (-not $uv) { $uv = Join-Path $env:USERPROFILE ".local\bin\uv.exe" }
if (-not (Test-Path $uv)) {
    Say "uv is not installed: getting it from astral.sh (no administrator needed)"
    $ErrorActionPreference = "Continue"
    powershell.exe -NoProfile -InputFormat None -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex" 2>&1 |
        ForEach-Object { Write-Host "$_" }
    $ErrorActionPreference = "Stop"
    if (-not (Test-Path $uv)) { throw "uv could not be installed. Install it yourself (winget install astral-sh.uv) and run this again." }
}

# 2. the environment
$ok = $false
if (Test-Path $py) { $ok = (& $py -c "import sys; print(sys.version_info >= (3, 12))") -eq "True" }
if ($ok) {
    Say "Environment: $(& $py --version) in .venv stays"
} else {
    Say "Environment: making .venv with Python 3.12 or newer"
    if (Test-Path $venv) { Rename-Item $venv "$venv.old-$(Get-Date -Format yyyyMMdd-HHmmss)" }
    $ErrorActionPreference = "Continue"
    & $uv venv --python ">=3.12" $venv 2>&1 | ForEach-Object { Write-Host "$_" }
    $ErrorActionPreference = "Stop"
    if ($LASTEXITCODE -ne 0) { throw "uv could not make .venv (see above)." }
}
Say "Packages"
$ErrorActionPreference = "Continue"
& $uv pip install --python $py -r (Join-Path $here "requirements.txt") "PySide6-Essentials>=6.6" 2>&1 |
    ForEach-Object { Write-Host "$_" }
$ErrorActionPreference = "Stop"
if ($LASTEXITCODE -ne 0) { throw "The packages could not be installed (see above)." }

# 3. the Start menu
New-Item -ItemType Directory -Force $menu | Out-Null
Make-Link (Join-Path $menu "SC Cockpit Relay setup.lnk") "-m bridge.setup" "Setup of SC Cockpit Relay"
Make-Link (Join-Path $menu "SC Cockpit Relay panel.lnk") "-m bridge.panel --toggle" "The cockpit panel on your second monitor"
Make-Link (Join-Path $menu "SC Cockpit Relay keybinds.lnk") "-m bridge.setup --page keybinds" "Your Star Citizen key bindings and their backups"
Make-Link (Join-Path $menu "SC Cockpit Relay missions.lnk") "-m bridge.setup --page missions" "What missions pay and the blueprints you have"
Make-Link (Join-Path $menu "SC Cockpit Relay tray icon.lnk") "-m bridge.tray" "The icon next to the clock"
Say "Start menu: SC Cockpit Relay (setup, panel, keybinds, tray icon)"

# 4. at login, and right away
if (-not $NoAutostart) {
    Make-Link $bridgeLink "-m bridge" "SC Cockpit Relay bridge"
    Make-Link $trayLink "-m bridge.tray" "SC Cockpit Relay tray icon"
    Stop-Ours '-m bridge(\.tray)?\s*$'              # after an update both start again with the new version
    Start-Process -FilePath $pyw -ArgumentList "-m", "bridge" -WorkingDirectory $here
    Start-Process -FilePath $pyw -ArgumentList "-m", "bridge.tray" -WorkingDirectory $here
    Say "The bridge and the tray icon start at login, and are running now."
}

# 5. what is still needed by hand
if (-not (Test-Path "C:\Program Files\vJoy\x64\vJoyInterface.dll")) {
    Say "vJoy is not installed: the touch strips cannot move axes in the game (keys work without it)."
    Write-Host "   https://github.com/BrunnerInnovation/vJoy/releases  (signed for Windows 10/11)"
    Write-Host "   Then in 'Configure vJoy': device 1 with the axes X, Y, Z and Rx and 32 buttons."
}
Write-Host ""
Write-Host "Star Citizen's telemetry: user.cfg in the game folder needs two lines; the setup window adds them."
if (-not $NoSetup) { Start-Process -FilePath $pyw -ArgumentList "-m", "bridge.setup" -WorkingDirectory $here }
