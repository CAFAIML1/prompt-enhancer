#!/usr/bin/env bash
set -euo pipefail

BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/256x256/apps"
AUTOSTART_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/autostart"

# Stop any running instance gracefully
if command -v prompt-enhancer >/dev/null 2>&1; then
    prompt-enhancer --quit >/dev/null 2>&1 || true
elif [[ -x "${BIN_DIR}/prompt-enhancer" ]]; then
    "${BIN_DIR}/prompt-enhancer" --quit >/dev/null 2>&1 || true
fi

rm -f \
    "${BIN_DIR}/prompt-enhancer" \
    "${BIN_DIR}/prompt-enhancer-mcp" \
    "${APP_DIR}/prompt-enhancer.desktop" \
    "${AUTOSTART_DIR}/prompt-enhancer.desktop" \
    "${ICON_DIR}/prompt-enhancer.png"

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APP_DIR" >/dev/null 2>&1 || true
fi

echo "Prompt Enhancer user files removed."
echo "Note: user config (~/.config/prompt-enhancer) was preserved."
