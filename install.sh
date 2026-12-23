#!/usr/bin/env bash
set -euo pipefail

# Installs Prompt Enhancer on Linux (either from a release bundle or from source).
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
APP_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/256x256/apps"
AUTOSTART_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/autostart"

ENABLE_AUTOSTART=0
for arg in "$@"; do
    case "$arg" in
        --autostart) ENABLE_AUTOSTART=1 ;;
        -h|--help)
            echo "Usage: $0 [--autostart]"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg" >&2
            exit 1
            ;;
    esac
done

mkdir -p "$BIN_DIR" "$APP_DIR" "$ICON_DIR"

if [[ -x "${SCRIPT_DIR}/prompt-enhancer" ]]; then
    # Release bundle mode
    echo "Installing Prompt Enhancer from release bundle..."
    install -m 0755 "${SCRIPT_DIR}/prompt-enhancer" "${BIN_DIR}/prompt-enhancer"
    if [[ -f "${SCRIPT_DIR}/prompt-enhancer-mcp" ]]; then
        install -m 0755 "${SCRIPT_DIR}/prompt-enhancer-mcp" "${BIN_DIR}/prompt-enhancer-mcp"
    else
        cat > "${BIN_DIR}/prompt-enhancer-mcp" <<EOF
#!/usr/bin/env bash
exec "${BIN_DIR}/prompt-enhancer" --mcp "\$@"
EOF
        chmod 0755 "${BIN_DIR}/prompt-enhancer-mcp"
    fi
    if [[ -f "${SCRIPT_DIR}/prompt-enhancer.png" ]]; then
        install -m 0644 "${SCRIPT_DIR}/prompt-enhancer.png" "${ICON_DIR}/prompt-enhancer.png"
    fi
    SRC_DESKTOP="${SCRIPT_DIR}/prompt-enhancer.desktop"
elif [[ -f "${SCRIPT_DIR}/pyproject.toml" ]]; then
    # Source repository mode
    echo "Installing Prompt Enhancer from source..."
    PYTHON_BIN="${PYTHON:-python3}"
    if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
        echo "Error: python3 not found. Please install Python 3.10+." >&2
        exit 1
    fi
    VENV_DIR="${SCRIPT_DIR}/.venv"
    if [[ ! -x "${VENV_DIR}/bin/python" ]]; then
        "$PYTHON_BIN" -m venv "$VENV_DIR"
    fi
    "${VENV_DIR}/bin/python" -m pip install --upgrade pip
    "${VENV_DIR}/bin/python" -m pip install -r "${SCRIPT_DIR}/requirements.txt"
    "${VENV_DIR}/bin/python" -m pip install --no-deps -e "$SCRIPT_DIR"

    cat > "${BIN_DIR}/prompt-enhancer" <<EOF
#!/usr/bin/env bash
exec "${VENV_DIR}/bin/python" -m prompt_enhancer "\$@"
EOF
    chmod 0755 "${BIN_DIR}/prompt-enhancer"

    cat > "${BIN_DIR}/prompt-enhancer-mcp" <<EOF
#!/usr/bin/env bash
exec "${VENV_DIR}/bin/python" -m prompt_enhancer.mcp_server "\$@"
EOF
    chmod 0755 "${BIN_DIR}/prompt-enhancer-mcp"

    if [[ -f "${SCRIPT_DIR}/assets/icon.png" ]]; then
        install -m 0644 "${SCRIPT_DIR}/assets/icon.png" "${ICON_DIR}/prompt-enhancer.png"
    fi
    SRC_DESKTOP="${SCRIPT_DIR}/packaging/linux/prompt-enhancer.desktop"
else
    echo "Error: run install.sh from either a Prompt Enhancer release bundle or source repo." >&2
    exit 1
fi

if [[ -f "$SRC_DESKTOP" ]]; then
    sed \
        -e "s|^Exec=prompt-enhancer --grab$|Exec=${BIN_DIR}/prompt-enhancer --grab|" \
        -e "s|^Exec=prompt-enhancer$|Exec=${BIN_DIR}/prompt-enhancer|" \
        "$SRC_DESKTOP" > "${APP_DIR}/prompt-enhancer.desktop"
    chmod 0644 "${APP_DIR}/prompt-enhancer.desktop"
fi

if [[ "$ENABLE_AUTOSTART" -eq 1 ]]; then
    mkdir -p "$AUTOSTART_DIR"
    cat > "${AUTOSTART_DIR}/prompt-enhancer.desktop" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=Prompt Enhancer
Comment=Turn rough Ukrainian/Russian tasks into structured English prompts
Exec=${BIN_DIR}/prompt-enhancer --minimized
Icon=prompt-enhancer
Terminal=false
Categories=Development;Utility;
X-GNOME-Autostart-enabled=true
EOF
    chmod 0644 "${AUTOSTART_DIR}/prompt-enhancer.desktop"
fi

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APP_DIR" >/dev/null 2>&1 || true
fi

echo ""
echo "Installed:"
echo "  GUI: ${BIN_DIR}/prompt-enhancer"
echo "  MCP: ${BIN_DIR}/prompt-enhancer-mcp"
echo "  Desktop entry: ${APP_DIR}/prompt-enhancer.desktop"
if [[ "$ENABLE_AUTOSTART" -eq 1 ]]; then
    echo "  Autostart: ${AUTOSTART_DIR}/prompt-enhancer.desktop"
fi
echo ""
case ":${PATH}:" in
    *":${BIN_DIR}:"*) ;;
    *)
        echo "Note: ${BIN_DIR} is not in your PATH. Add it in your shell profile:"
        echo "  export PATH=\"${BIN_DIR}:\$PATH\""
        echo ""
        ;;
esac
echo "Tip: bind a global shortcut (e.g. Ctrl+Alt+E) in your desktop settings to:"
echo "  ${BIN_DIR}/prompt-enhancer --grab"
echo "Tip: install 'libsecret-tools' if you want API keys stored in your Linux keyring."
