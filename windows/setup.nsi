; SC-Cockpit-Relay-Setup.exe: installs SC Cockpit Relay on Windows 10/11, or updates it to the newest version.
;
; It carries no program files itself: it runs get.ps1, which downloads the newest version from GitHub into
; the folder and runs install.ps1 there (uv, Python, packages, Start menu, start at login, setup window).
; So the same setup program always installs the newest version, and running it again is the update.
; Per user, no administrator. Uninstall: Windows Settings, Apps (your config.yaml, backups and models stay).
;
; Build (Linux or Windows, NSIS 3): makensis windows/setup.nsi  -> windows/SC-Cockpit-Relay-Setup.exe
; GitHub Actions builds, tests and publishes it: .github/workflows/windows-setup.yml
Unicode true
SetCompressor /SOLID lzma

!define NAME "SC Cockpit Relay"
!define SLUG "sc-cockpit-relay"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${SLUG}"
!define REPO "https://github.com/MrMaco/sc-cockpit-relay"

Name "${NAME}"
OutFile "SC-Cockpit-Relay-Setup.exe"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\${SLUG}"
InstallDirRegKey HKCU "${UNINSTKEY}" "InstallLocation"
ShowInstDetails show
ShowUninstDetails show
BrandingText "${NAME}"

VIProductVersion "1.0.0.0"
VIAddVersionKey "ProductName" "${NAME}"
VIAddVersionKey "FileDescription" "${NAME} setup (downloads the newest version)"
VIAddVersionKey "FileVersion" "1.0.0"
VIAddVersionKey "LegalCopyright" "${REPO}"

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"

Var PS   ; the 64-bit Windows PowerShell: this setup program is 32-bit, and from it Windows starts the 32-bit
         ; one, which would get a 32-bit uv and Python (PySide6 has no 32-bit packages)

!define MUI_ICON "icon.ico"
!define MUI_UNICON "icon.ico"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "${NAME}"
!define MUI_WELCOMEPAGE_TEXT "This installs ${NAME}, or updates it to the newest version.$\r$\n$\r$\n\
It downloads the newest version from GitHub, then Python and the packages it needs: a few minutes and \
about 300 MB on disk the first time. No administrator is needed; everything goes into your own user folder.$\r$\n$\r$\n\
At the end the setup window opens: pick your Star Citizen folder there. The game may keep running."
!define MUI_FINISHPAGE_TITLE "${NAME} is ready"
!define MUI_FINISHPAGE_TEXT "The bridge and the icon next to the clock are running and start at every login.$\r$\n$\r$\n\
The setup window has opened in Edge: pick your Star Citizen folder there. You find it again in the Start \
menu, under ${NAME}.$\r$\n$\r$\n\
To update later, run this setup program again: it always installs the newest version."
!define MUI_FINISHPAGE_LINK "Instructions and help on GitHub"
!define MUI_FINISHPAGE_LINK_LOCATION "${REPO}#readme"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

!macro FindPowerShell
  StrCpy $PS "$SYSDIR\WindowsPowerShell\v1.0\powershell.exe"
  ${If} ${RunningX64}
  ${AndIf} ${FileExists} "$WINDIR\sysnative\WindowsPowerShell\v1.0\powershell.exe"
    StrCpy $PS "$WINDIR\sysnative\WindowsPowerShell\v1.0\powershell.exe"
  ${EndIf}
!macroend

Section "Install"
  InitPluginsDir
  File "/oname=$PLUGINSDIR\get.ps1" "get.ps1"
  System::Call 'Kernel32::SetEnvironmentVariable(t "SCCR_DIR", t "$INSTDIR") i'
  !insertmacro FindPowerShell
  DetailPrint "Downloading and installing; the first time this takes a few minutes."
  nsExec::ExecToLog '"$PS" -NoProfile -InputFormat None -ExecutionPolicy Bypass -File "$PLUGINSDIR\get.ps1"'
  Pop $0
  ${If} $0 != "0"
    DetailPrint "Stopped ($0). The lines above say why; they are also in $TEMP\sc-cockpit-relay-setup.log"
    SetErrorLevel 3
    MessageBox MB_ICONSTOP|MB_OK "The installation stopped. The lines in the window say why; they are also in$\r$\n\
$TEMP\sc-cockpit-relay-setup.log$\r$\n$\r$\n\
Often it is the internet connection or a virus scanner; running this again continues where it stopped." /SD IDOK
    Abort
  ${EndIf}

  WriteUninstaller "$INSTDIR\uninstall.exe"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "${NAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "Publisher" "${NAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "URLInfoAbout" "${REPO}"
  WriteRegStr HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\uninstall.exe"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegStr HKCU "${UNINSTKEY}" "QuietUninstallString" '"$INSTDIR\uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  DetailPrint "Stopping the bridge and the icon, and their start at login"
  !insertmacro FindPowerShell
  ${If} ${FileExists} "$INSTDIR\install.ps1"
    nsExec::ExecToLog '"$PS" -NoProfile -InputFormat None -ExecutionPolicy Bypass -File "$INSTDIR\install.ps1" -Off'
    Pop $0
  ${EndIf}
  RMDir /r "$SMPROGRAMS\${NAME}"
  DetailPrint "Removing the program; your config.yaml, backups and models stay in $INSTDIR"
  nsExec::ExecToLog `"$PS" -NoProfile -InputFormat None -Command "Get-ChildItem -LiteralPath '$INSTDIR' -Force | Where-Object { $$_.Name -notin @('config.yaml', 'backups', 'models') } | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue"`
  Pop $0
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINSTKEY}"
SectionEnd
