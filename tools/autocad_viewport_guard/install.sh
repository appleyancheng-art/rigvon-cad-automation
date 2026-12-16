#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_NAME="AutoCAD视口守护"
BUNDLE_ID="com.rigvon.autocad-viewport-guard"
INSTALL_DIR="$HOME/Applications"
APP_BUNDLE="$INSTALL_DIR/${APP_NAME}.app"
EXE_NAME="AutoCADViewportGuard"
PLIST_DIR="$HOME/Library/LaunchAgents"
LAUNCH_PLIST="$PLIST_DIR/${BUNDLE_ID}.plist"
LOG_FILE="$HOME/Library/Logs/rigvon-autocad-viewport-guard.log"

mkdir -p "$INSTALL_DIR" "$PLIST_DIR" "$HOME/Library/Logs"

# Stage and verify everything while the previous service is still available.
umask 077
LIVE="$APP_BUNDLE"
PLIST="$LAUNCH_PLIST"
STAGE="$(mktemp -d "$INSTALL_DIR/.viewport.XXXXXXXX")"
APP_BUNDLE="$STAGE/$APP_NAME.app"
LAUNCH_PLIST="$STAGE/$BUNDLE_ID.plist"
DOMAIN="gui/$(id -u)"
SERVICE="$DOMAIN/$BUNDLE_ID"
[[ ! -L "$LIVE" && ! -L "$PLIST" && ! -L "$LOG_FILE" ]] || exit 1
# Build .app bundle cleanly
mkdir -p "$APP_BUNDLE/Contents/MacOS" "$APP_BUNDLE/Contents/Resources"

cat > "$APP_BUNDLE/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>zh_CN</string>
    <key>CFBundleDisplayName</key>
    <string>${APP_NAME}</string>
    <key>CFBundleExecutable</key>
    <string>${EXE_NAME}</string>
    <key>CFBundleIdentifier</key>
    <string>${BUNDLE_ID}</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>${APP_NAME}</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>1.0.0</string>
    <key>CFBundleVersion</key>
    <string>1</string>
    <key>LSMinimumSystemVersion</key>
    <string>13.0</string>
    <key>LSUIElement</key>
    <true/>
</dict>
</plist>
EOF

echo "Compiling native Swift binary..."
swiftc -O -framework Cocoa -framework ApplicationServices \
    "$SCRIPT_DIR/main.swift" \
    -o "$APP_BUNDLE/Contents/MacOS/${EXE_NAME}"

echo "Signing app bundle (${BUNDLE_ID})..."
codesign --force --deep --sign - --identifier "$BUNDLE_ID" "$APP_BUNDLE" >/dev/null 2>&1

# Write LaunchAgent for automatic startup on login
cat > "$LAUNCH_PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${BUNDLE_ID}</string>
    <key>ProgramArguments</key>
    <array>
        <string>${LIVE}/Contents/MacOS/${EXE_NAME}</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <dict>
        <key>SuccessfulExit</key>
        <false/>
    </dict>
    <key>ProcessType</key>
    <string>Interactive</string>
    <key>StandardOutPath</key>
    <string>${LOG_FILE}</string>
    <key>StandardErrorPath</key>
    <string>${LOG_FILE}</string>
</dict>
</plist>
EOF

plutil -lint "$LAUNCH_PLIST" "$APP_BUNDLE/Contents/Info.plist"
codesign --verify --deep --strict "$APP_BUNDLE"
[[ "$("$APP_BUNDLE/Contents/MacOS/$EXE_NAME" --self-test)" == viewport-guard-ok ]]
if [[ -e "$HOME/.acmcp/agent.lock" ]]; then
  echo "CAD session active. Installer stopped before switching." >&2
  exit 1
fi
was_loaded=0
had_app=0
had_plist=0
launchctl print "$SERVICE" >/dev/null 2>&1 && was_loaded=1
[[ ! -e "$LIVE" ]] || had_app=1
[[ ! -e "$PLIST" ]] || had_plist=1
if (( was_loaded && !had_plist )); then
  echo "Cannot recover the active service without its plist." >&2
  exit 1
fi
wait_for_service() {
  local want="$1" attempt state
  for ((attempt=0; attempt<30; attempt++)); do
    if state="$(launchctl print "$SERVICE" 2>/dev/null)"; then
      if [[ "$want" == running ]] && grep -Eq '^[[:space:]]*state = running[[:space:]]*$' <<< "$state"; then
        return 0
      fi
    elif [[ "$want" == absent ]]; then
      return 0
    fi
    sleep 0.2
  done
  echo "Service did not reach $want in time" >&2
  return 1
}
switch_started=0
rollback() {
  local status=$?
  trap - EXIT
  set +e
  if (( switch_started )) && launchctl print "$SERVICE" >/dev/null 2>&1; then
    launchctl bootout "$SERVICE" >/dev/null 2>&1
    wait_for_service absent || { echo "Stop failed. Backups in $STAGE" >&2; exit "$status"; }
  fi
  if [[ -d "$STAGE/previous.app" ]] || (( !had_app )); then
    if [[ -e "$LIVE" ]]; then mv "$LIVE" "$STAGE/failed.app"; fi
    if (( had_app )); then mv "$STAGE/previous.app" "$LIVE"; fi
  fi
  if [[ -f "$STAGE/previous.plist" ]] || (( !had_plist )); then
    if [[ -e "$PLIST" ]]; then mv "$PLIST" "$STAGE/failed.plist"; fi
    if (( had_plist )); then mv "$STAGE/previous.plist" "$PLIST"; fi
  fi
  if (( was_loaded )) && ! launchctl print "$SERVICE" >/dev/null 2>&1; then
    (launchctl bootstrap "$DOMAIN" "$PLIST" && wait_for_service running) || echo "Previous service needs manual recovery" >&2
  fi
  echo "Switch failed. Inspect recovery files in $STAGE" >&2
  exit "$status"
}
trap rollback EXIT
if (( was_loaded )); then
  launchctl bootout "$SERVICE"
  wait_for_service absent
fi
switch_started=1
if (( had_app )); then mv "$LIVE" "$STAGE/previous.app"; fi
if (( had_plist )); then mv "$PLIST" "$STAGE/previous.plist"; fi
mv "$APP_BUNDLE" "$LIVE"
mv "$LAUNCH_PLIST" "$PLIST"
launchctl bootstrap "$DOMAIN" "$PLIST"
wait_for_service running
trap - EXIT
echo "Installed and verified $LIVE. Backups in $STAGE"
