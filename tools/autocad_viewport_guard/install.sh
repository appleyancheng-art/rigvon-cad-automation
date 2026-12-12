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

# Stop existing instance if running
launchctl bootout "gui/$(id -u)/${BUNDLE_ID}" >/dev/null 2>&1 || true
pkill -x "$EXE_NAME" >/dev/null 2>&1 || true
sleep 0.3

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
        <string>${APP_BUNDLE}/Contents/MacOS/${EXE_NAME}</string>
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

: > "$LOG_FILE"
launchctl bootstrap "gui/$(id -u)" "$LAUNCH_PLIST"
sleep 1.5
echo "Installed app: $APP_BUNDLE"
echo "Installed & started LaunchAgent: $LAUNCH_PLIST"
pgrep -fl "$EXE_NAME" || true
cat "$LOG_FILE" || true
