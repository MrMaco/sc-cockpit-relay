#!/usr/bin/env bash
# Collects system info for the SC Cockpit Relay project.
# Read-only; changes nothing. Writes to system-info.md in this folder.
set -u
OUT="$(dirname "$0")/system-info.md"

h() { printf '\n## %s\n\n' "$1"; }
have() { command -v "$1" >/dev/null 2>&1; }
code() { printf '```\n'; cat; printf '```\n'; }
# ind PREFIX EMPTYTEXT: puts PREFIX before every line, or shows EMPTYTEXT when nothing comes in
ind() { local s; s=$(cat); if [ -n "$s" ]; then printf '%s\n' "$s" | sed "s/^/$1/"; else printf '%s%s\n' "$1" "$2"; fi; }

{
printf '# System info\n\nMade on %s by collect_info.sh\n' "$(date '+%Y-%m-%d %H:%M')"

h "System"
{
  echo "Distribution: $(. /etc/os-release 2>/dev/null; echo "${PRETTY_NAME:-unknown}")"
  echo "Kernel      : $(uname -r)"
  echo "Session     : ${XDG_SESSION_TYPE:-unknown} (${XDG_CURRENT_DESKTOP:-unknown})"
  echo "User        : $(id -un), groups: $(id -nG)"
} | code

h "Tools"
{
  for t in python3 git grpcurl jq evtest wpctl lutris steam; do
    if have "$t"; then
      v=$("$t" --version 2>/dev/null | head -n1)
      printf '%-8s : present %s\n' "$t" "${v:+($v)}"
    else
      printf '%-8s : missing\n' "$t"
    fi
  done
} | code

h "Star Citizen installations"
mapfile -t SC_DIRS < <(find "$HOME" -maxdepth 9 -type d -path '*Roberts Space Industries/StarCitizen' \
  -not -path '*/.cache/*' 2>/dev/null)
if [ ${#SC_DIRS[@]} -eq 0 ]; then
  echo "No folder 'Roberts Space Industries/StarCitizen' found under $HOME."
  echo "If the game is somewhere else, fill in the path yourself."
else
  for d in "${SC_DIRS[@]}"; do
    printf '### %s\n\n' "$d"
    {
      prefix="${d%%/drive_c/*}"
      echo "Wine prefix: $prefix"
      if [ -f "$prefix/sc-launch.sh" ]; then
        echo "LUG launch script: $prefix/sc-launch.sh"
        echo "  telemetry lines in it:"
        grep -n 'GRPC' "$prefix/sc-launch.sh" | ind '    ' '(none)'
      else
        echo "LUG launch script sc-launch.sh not found in the prefix"
      fi
      for ch in LIVE PTU EPTU TECH-PREVIEW HOTFIX; do
        [ -d "$d/$ch" ] || continue
        echo "Channel $ch:"
        for f in "Bin64/StarCitizen.exe" "user.cfg" "Game.log"; do
          if [ -e "$d/$ch/$f" ]; then printf '  [yes] %s\n' "$f"; else printf '  [no]  %s\n' "$f"; fi
        done
        if [ -f "$d/$ch/user.cfg" ]; then
          echo "  telemetry lines in user.cfg:"
          grep -Ei 'grpc|telemetry' "$d/$ch/user.cfg" | ind '    ' '(none)'
        fi
        echo "  actionmaps.xml (letter case matters on Linux):"
        mapfile -t AM < <(find "$d/$ch" -maxdepth 7 -iname actionmaps.xml 2>/dev/null)
        if [ ${#AM[@]} -eq 0 ]; then
          echo "    not found (no custom bindings saved yet?)"
        else
          for a in "${AM[@]}"; do
            echo "    ${a#"$d/$ch/"}"
            grep -o '<options type="[a-z]*" instance="[0-9]*"[^/]*' "$a" | ind '      ' '(no devices listed)'
          done
        fi
        echo "  exported profiles (Controls/Mappings):"
        find "$d/$ch" -maxdepth 7 -ipath '*controls/mappings/*' -iname '*.xml' 2>/dev/null \
          | sed "s|^$d/$ch/||" | ind '    ' '(none)'
      done
    } | code
  done
fi

h "Telemetry port (only while the game is running)"
ss -ltn 2>/dev/null | grep -E ':2942\b' | ind '' 'Port 2942 is not listening now.' | code

h "Companion"
{
  echo "Processes:"
  pgrep -a -i companion 2>/dev/null | ind '  ' 'no running Companion process found'
  echo "Possible config folders:"
  ls -d "$HOME"/.config/companion* "$HOME"/companion* "$HOME"/.var/app/*ompanion* 2>/dev/null \
    | ind '  ' 'none found'
  echo "Listening ports of Companion/node:"
  ss -ltnp 2>/dev/null | grep -Ei 'companion|node' | ind '  ' 'none found (is Companion running?)'
} | code

h "Input devices (sticks, Razer)"
{
  grep -E '^N: Name=' /proc/bus/input/devices 2>/dev/null \
    | grep -Ei 'thrustmaster|t\.16000|logitech|extreme|razer|loupedeck|joystick' \
    | ind '' 'No sticks or Razer recognised in /proc/bus/input/devices.'
  echo
  echo "/dev/input/by-id:"
  ls /dev/input/by-id 2>/dev/null | grep -Ei 'joystick|event' | ind '  ' 'nothing found'
  echo
  echo "USB (lsusb):"
  if have lsusb; then
    lsusb | grep -Ei 'thrustmaster|logitech|razer|loupedeck' | ind '  ' 'nothing recognised'
  else
    echo "  lsusb is missing"
  fi
} | code

h "uinput (for the virtual joystick and keyboard)"
{
  ls -l /dev/uinput 2>/dev/null || echo "/dev/uinput not found"
  if [ -w /dev/uinput ]; then echo "Writable for $(id -un): yes"; else echo "Writable for $(id -un): no (needs the input group or a udev rule)"; fi
} | code

h "Fill in yourself"
cat <<'EOF'
- Star Citizen launcher (LUG helper, Lutris or Steam) and where you set environment variables:
- Companion: web port (see Settings) and whether the HTTP API is on:
- How Companion sends keys to the game now (if it does):
- Controller in the button boxes:
EOF
} > "$OUT"

echo "Done: $OUT"
