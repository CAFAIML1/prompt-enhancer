#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON_BIN="${PYTHON:-python3}"
VERSION="$("$PYTHON_BIN" -c "import prompt_enhancer; print(prompt_enhancer.__version__)")"
echo "Building Prompt Enhancer v${VERSION} for Linux..."

mkdir -p dist

# Generate crisp 256x256 PNG icon from vector icon generator
QT_QPA_PLATFORM=offscreen "$PYTHON_BIN" - <<'PY'
import sys
from pathlib import Path
from PySide6.QtGui import QGuiApplication
from prompt_enhancer.icons import create_app_icon

app = QGuiApplication(sys.argv)
icon = create_app_icon(256)
pixmap = icon.pixmap(256, 256)
out = Path("dist/prompt-enhancer.png")
out.parent.mkdir(parents=True, exist_ok=True)
if not pixmap.save(str(out), "PNG"):
    raise SystemExit("Failed to save dist/prompt-enhancer.png")
print(f"Generated {out} ({out.stat().st_size} bytes)")
PY

# Build standalone Linux binary with PyInstaller
"$PYTHON_BIN" -m PyInstaller --noconfirm --clean --onefile \
    --name "prompt-enhancer" \
    --exclude-module PySide6.QtWebEngineCore \
    --exclude-module PySide6.QtWebEngineWidgets \
    --exclude-module PySide6.QtWebEngineQuick \
    --exclude-module PySide6.QtQml \
    --exclude-module PySide6.QtQuick \
    --exclude-module PySide6.Qt3DCore \
    --exclude-module PySide6.QtMultimedia \
    --exclude-module PySide6.QtSql \
    --exclude-module PySide6.QtPdf \
    --exclude-module tkinter \
    --exclude-module pygments \
    --exclude-module numpy \
    --exclude-module PIL \
    app.pyw

BIN_PATH="${ROOT}/dist/prompt-enhancer"
chmod 0755 "$BIN_PATH"

# Smoke-test built binary (--version and --mcp JSON-RPC initialize)
echo "Smoke-testing binary..."
VER_OUT="$(QT_QPA_PLATFORM=offscreen "$BIN_PATH" --version)"
echo "  --version => ${VER_OUT}"
echo "$VER_OUT" | grep -qF "$VERSION"

MCP_OUT="$(printf '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n' | QT_QPA_PLATFORM=offscreen "$BIN_PATH" --mcp)"
echo "  --mcp => ${MCP_OUT}"
echo "$MCP_OUT" | grep -qF '"serverInfo"'
echo "$MCP_OUT" | grep -qF "$VERSION"

# Build portable .tar.gz bundle
STAGE_NAME="prompt-enhancer-linux-x86_64"
STAGE_DIR="${ROOT}/dist/${STAGE_NAME}"
rm -rf "$STAGE_DIR"
mkdir -p "$STAGE_DIR"

cp "$BIN_PATH" "${STAGE_DIR}/prompt-enhancer"
chmod 0755 "${STAGE_DIR}/prompt-enhancer"

cat > "${STAGE_DIR}/prompt-enhancer-mcp" <<'EOF'
#!/bin/sh
DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
exec "${DIR}/prompt-enhancer" --mcp "$@"
EOF
chmod 0755 "${STAGE_DIR}/prompt-enhancer-mcp"

cp "${ROOT}/dist/prompt-enhancer.png" "${STAGE_DIR}/prompt-enhancer.png"
cp "${ROOT}/packaging/linux/prompt-enhancer.desktop" "${STAGE_DIR}/prompt-enhancer.desktop"
cp "${ROOT}/install.sh" "${STAGE_DIR}/install.sh"
cp "${ROOT}/uninstall.sh" "${STAGE_DIR}/uninstall.sh"
chmod 0755 "${STAGE_DIR}/install.sh" "${STAGE_DIR}/uninstall.sh"

tar -C "${ROOT}/dist" -czf "${ROOT}/dist/${STAGE_NAME}.tar.gz" "$STAGE_NAME"
rm -rf "$STAGE_DIR"
echo "Created dist/${STAGE_NAME}.tar.gz"

# Build Debian/Ubuntu .deb package when dpkg-deb is available
if command -v dpkg-deb >/dev/null 2>&1; then
    DEB_NAME="prompt-enhancer_${VERSION}_amd64"
    DEB_ROOT="${ROOT}/dist/${DEB_NAME}"
    rm -rf "$DEB_ROOT"
    mkdir -p \
        "${DEB_ROOT}/DEBIAN" \
        "${DEB_ROOT}/usr/bin" \
        "${DEB_ROOT}/usr/share/applications" \
        "${DEB_ROOT}/usr/share/icons/hicolor/256x256/apps"

    install -m 0755 "$BIN_PATH" "${DEB_ROOT}/usr/bin/prompt-enhancer"
    cat > "${DEB_ROOT}/usr/bin/prompt-enhancer-mcp" <<'EOF'
#!/bin/sh
exec /usr/bin/prompt-enhancer --mcp "$@"
EOF
    chmod 0755 "${DEB_ROOT}/usr/bin/prompt-enhancer-mcp"
    install -m 0644 "${ROOT}/packaging/linux/prompt-enhancer.desktop" \
        "${DEB_ROOT}/usr/share/applications/prompt-enhancer.desktop"
    install -m 0644 "${ROOT}/dist/prompt-enhancer.png" \
        "${DEB_ROOT}/usr/share/icons/hicolor/256x256/apps/prompt-enhancer.png"

    cat > "${DEB_ROOT}/DEBIAN/control" <<EOF
Package: prompt-enhancer
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: amd64
Maintainer: CAFAIML <https://github.com/CAFAIML1/prompt-enhancer>
Depends: libgl1, libegl1, libxkbcommon0, libdbus-1-3
Recommends: libsecret-tools
Homepage: https://github.com/CAFAIML1/prompt-enhancer
Description: Cross-platform desktop prompt engineer and MCP server
 Turns rough Ukrainian or Russian task descriptions into crisp, structured
 English prompts with Fast/Deep pipelines, 10 modular profiles, Secret Guard,
 cost controls, OS keyring storage, and an integrated MCP stdio server.
EOF

    dpkg-deb --root-owner-group --build "$DEB_ROOT" "${ROOT}/dist/${DEB_NAME}.deb"
    rm -rf "$DEB_ROOT"
    echo "Created dist/${DEB_NAME}.deb"
else
    echo "Warning: dpkg-deb not found; skipped .deb package build."
fi

ls -lh "${ROOT}/dist"
