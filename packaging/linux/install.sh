#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "$0")" && pwd)"
BIN_DIR="$HOME/.local/bin"
APP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/256x256/apps"

mkdir -p "$BIN_DIR" "$APP_DIR" "$ICON_DIR"
install -m 755 "$DIR/Sonora" "$BIN_DIR/Sonora"
install -m 644 "$DIR/sonora.png" "$ICON_DIR/sonora.png"
sed "s|^Exec=.*|Exec=$BIN_DIR/Sonora|" "$DIR/sonora.desktop" > "$APP_DIR/sonora.desktop"
update-desktop-database "$APP_DIR" >/dev/null 2>&1 || true

echo "Sonora installed."
echo "Run it from the applications menu or with: $BIN_DIR/Sonora"
