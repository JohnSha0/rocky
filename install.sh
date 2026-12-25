#!/usr/bin/env bash
set -euo pipefail

# One-command installer for Rocky Desktop on Ubuntu / Xubuntu (X11).
APP_DIR="$(cd -- "$(dirname -- "$0")" && pwd)"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

if command -v apt-get >/dev/null 2>&1; then
  sudo apt-get update
  sudo apt-get install -y python3 python3-gi python3-gi-cairo gir1.2-gtk-3.0 xdotool x11-utils pulseaudio-utils
fi

mkdir -p "$APPS_DIR"
cat > "$APPS_DIR/rocky-desktop.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Rocky Desktop
Comment=Local desktop companion
Exec=/usr/bin/python3 "$APP_DIR/rocky.py"
Icon=$APP_DIR/rocky-icon.png
Categories=Utility;
Terminal=false
EOF

echo "Rocky Desktop installed! Launch from Applications -> Accessories -> Rocky Desktop."
