# SC Cockpit Relay for Windows: download the newest version and install it, or update the one you have.
#
# This is what SC-Cockpit-Relay-Setup.exe runs (windows/setup.nsi). By hand, in PowerShell:
#   irm https://raw.githubusercontent.com/MrMaco/sc-cockpit-relay/main/windows/get.ps1 | iex
#
# Where: %LOCALAPPDATA%\Programs\sc-cockpit-relay, no administrator needed. An update replaces the
# program's files and keeps your own: config.yaml, cache, logs, backups, models and the rest that is not
# part of the program (a settings file of the program that you changed, like dashboard.yaml, goes to
# backups\before-update-<time>\ first). Then install.ps1 in that folder does the rest: uv, Python and
# the packages in .venv, the Start menu, the start at login, and it opens the setup window.
#
# Settings through the environment (the setup program sets SCCR_DIR to its folder):
#   SCCR_DIR           the folder                    SCCR_BRANCH   the branch (main)
#   SCCR_REPO          owner/name on GitHub          SCCR_INSTALL_ARGS  for install.ps1, e.g. "-NoSetup -NoAutostart"
& {                                        # in a block of its own: run with iex, it leaves your session as it was
    $ErrorActionPreference = "Stop"
    $ProgressPreference = "SilentlyContinue"      # Windows PowerShell's progress bar makes a download very slow
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    $repo = if ($env:SCCR_REPO) { $env:SCCR_REPO } else { "MrMaco/sc-cockpit-relay" }
    $branch = if ($env:SCCR_BRANCH) { $env:SCCR_BRANCH } else { "main" }
    $dir = if ($env:SCCR_DIR) { $env:SCCR_DIR } else { Join-Path $env:LOCALAPPDATA "Programs\sc-cockpit-relay" }
    $installArgs = @(if ($env:SCCR_INSTALL_ARGS) { $env:SCCR_INSTALL_ARGS -split "\s+" | Where-Object { $_ } })
    $code = @("bridge", "dash")                   # folders with only the program's own files: made equal to the new version

    function Say($text) { Write-Host ""; Write-Host "== $text" }

    if (Test-Path (Join-Path $dir ".git")) {
        throw "$dir is a Git copy: update it with 'git pull' and install.ps1 there."
    }

    $tmp = Join-Path ([IO.Path]::GetTempPath()) ("sc-cockpit-relay-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    New-Item -ItemType Directory -Force $tmp | Out-Null
    try {
        # 1. which version: the newest commit (so you can say which one you have), else simply the branch
        $ref = $branch
        try {
            $commit = Invoke-RestMethod "https://api.github.com/repos/$repo/commits/$branch" -UseBasicParsing -Headers @{ "User-Agent" = "sc-cockpit-relay-setup" }
            if ($commit.sha) { $ref = $commit.sha }
        } catch {
            Write-Host "   (GitHub did not say which commit is the newest; taking '$branch')"
        }
        $label = if ($ref -ne $branch) { $ref.Substring(0, 7) } else { $branch }

        # 2. download and unpack
        Say "Downloading SC Cockpit Relay ($label) from github.com/$repo"
        $zip = Join-Path $tmp "sc-cockpit-relay.zip"
        Invoke-WebRequest "https://github.com/$repo/archive/$ref.zip" -OutFile $zip -UseBasicParsing
        Expand-Archive $zip (Join-Path $tmp "src") -Force
        $src = (Get-ChildItem (Join-Path $tmp "src") -Directory | Select-Object -First 1).FullName
        if (-not $src -or -not (Test-Path (Join-Path $src "install.ps1"))) { throw "The download does not look like SC Cockpit Relay." }

        # 3. into the folder: new and changed files over the old ones, your own files stay
        $update = Test-Path (Join-Path $dir "install.ps1")
        Say ($(if ($update) { "Updating $dir" } else { "Installing in $dir" }))
        New-Item -ItemType Directory -Force $dir | Out-Null
        # the settings files of the program itself (dashboard.yaml, ships.yaml ...) are replaced too: one you
        # changed is kept in backups\before-update-<time>\ first
        $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
        $saved = @()
        foreach ($f in Get-ChildItem $src -Filter *.yaml -File) {
            $old = Join-Path $dir $f.Name
            if ((Test-Path $old) -and (Get-FileHash $old).Hash -ne (Get-FileHash $f.FullName).Hash) {
                $to = Join-Path $dir "backups\before-update-$stamp"
                New-Item -ItemType Directory -Force $to | Out-Null
                Copy-Item $old $to
                $saved += $f.Name
            }
        }
        if ($saved) { Write-Host "   The previous $($saved -join ', ') are in backups\before-update-$stamp" }
        & robocopy $src $dir /E /R:2 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "Copying the files failed (robocopy $LASTEXITCODE). Is a file open somewhere?" }
        foreach ($sub in $code) {
            & robocopy (Join-Path $src $sub) (Join-Path $dir $sub) /MIR /R:2 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
            if ($LASTEXITCODE -ge 8) { throw "Copying $sub failed (robocopy $LASTEXITCODE)." }
        }
        Set-Content -Path (Join-Path $dir "installed-version.txt") -Encoding UTF8 -Value @(
            "SC Cockpit Relay $label", "from https://github.com/$repo ($branch)", "installed $(Get-Date -Format 'yyyy-MM-dd HH:mm')")
    } finally {
        Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    }

    # 4. the rest: Python, packages, Start menu, start at login (install.ps1 stops and starts the bridge itself)
    Say "Python and the packages (the first time a few minutes: about 300 MB)"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $dir "install.ps1") @installArgs
    if ($LASTEXITCODE -ne 0) { throw "install.ps1 stopped with code $LASTEXITCODE (see above)." }
    Say "Done: SC Cockpit Relay $label is in $dir"
}
