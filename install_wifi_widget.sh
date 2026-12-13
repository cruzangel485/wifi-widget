#!/usr/bin/env bash
# Instala el widget de wifi en el arranque de GNOME y lo lanza ahora.
#
# Uso:
#   bash install_wifi_widget.sh            # instala + inicia
#   bash install_wifi_widget.sh --no-start # solo instala
#   bash install_wifi_widget.sh --remove   # quita del arranque
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPT="$PROJECT_DIR/wifi_widget.py"
AUTOSTART="$HOME/.config/autostart"
APPS="$HOME/.local/share/applications"

if [[ "${1:-}" == "--remove" ]]; then
    rm -f "$AUTOSTART/wifi-widget.desktop" "$APPS/wifi-widget.desktop"
    pkill -f "wifi_widget.py" 2>/dev/null || true
    echo "Widget de wifi eliminado del arranque y detenido."
    exit 0
fi

if [[ ! -f "$SCRIPT" ]]; then
    echo "ERROR: no encuentro $SCRIPT" >&2
    exit 1
fi

if ! command -v python3 >/dev/null || ! python3 -c "import tkinter" 2>/dev/null; then
    echo "ERROR: falta python3 con tkinter (sudo apt install python3-tk)" >&2
    exit 1
fi

chmod +x "$SCRIPT"
mkdir -p "$AUTOSTART" "$APPS" "$HOME/.config/wifi-widget"

write_desktop() {
    local file="$1" nodisplay="$2"
    cat > "$file" <<EOF
[Desktop Entry]
Type=Application
Name=Widget WiFi
Comment=Dispositivos conectados a la red wifi (nombre, MAC e IP)
Exec=/usr/bin/python3 $SCRIPT --interval 120
Path=$PROJECT_DIR
Icon=network-wireless
Terminal=false
$nodisplay
StartupNotify=false
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=5
Categories=Network;Monitor;
EOF
}

write_desktop "$AUTOSTART/wifi-widget.desktop" "NoDisplay=true"
write_desktop "$APPS/wifi-widget.desktop" "NoDisplay=false"

if command -v update-desktop-database >/dev/null; then
    update-desktop-database "$APPS" 2>/dev/null || true
fi

echo "Instalado:"
echo "  $AUTOSTART/wifi-widget.desktop"
echo "  $APPS/wifi-widget.desktop"

if [[ "${1:-}" != "--no-start" ]]; then
    # Una sola instancia: no duplicar si ya está corriendo.
    if pgrep -f "wifi_widget.py" >/dev/null; then
        echo "El widget ya está en ejecución."
    else
        DISPLAY="${DISPLAY:-:0}" setsid nohup \
            /usr/bin/python3 "$SCRIPT" --interval 120 \
            >/tmp/wifi-widget.log 2>&1 &
        echo "Widget iniciado (log: /tmp/wifi-widget.log)."
    fi
fi
