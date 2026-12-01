#!/usr/bin/env bash
# Instalación/actualización desde un paquete previamente revisado, sin tokens de GitHub.
set -euo pipefail
if [[ "$EUID" -ne 0 || "$#" -ne 1 ]]; then
  echo "Uso: sudo bash streamlit_app/deploy/install.sh /ruta/al/paquete" >&2
  exit 1
fi
source_dir="$(realpath "$1")/streamlit_app"
test -f "$source_dir/app.py"
test -f "$source_dir/requirements.txt"
test -f "$source_dir/deploy/fund-intelligence.service"
test -f /etc/fund-intelligence.env
if ! id fundintelligence >/dev/null 2>&1; then
  useradd --system --home-dir /var/lib/fund-intelligence --shell /sbin/nologin fundintelligence
fi
dnf install -y python3.13 python3.13-pip
install -d -m 755 /opt/fund-intelligence/streamlit_app /opt/fund-intelligence/.streamlit
python3.13 -m venv /opt/fund-intelligence/.venv
/opt/fund-intelligence/.venv/bin/python -m pip install --only-binary=:all: -r "$source_dir/requirements.txt"
/opt/fund-intelligence/.venv/bin/python -m pip check
# Detener solo después de comprobar los requisitos; los archivos se copian con el servicio parado.
systemctl stop fund-intelligence.service 2>/dev/null || true
install -m 644 "$source_dir"/*.py "$source_dir/requirements.txt" /opt/fund-intelligence/streamlit_app/
install -m 644 "$source_dir/deploy/config.toml" /opt/fund-intelligence/.streamlit/config.toml
install -m 644 "$source_dir/deploy/fund-intelligence.service" /etc/systemd/system/fund-intelligence.service
chmod 644 /etc/fund-intelligence.env
systemctl daemon-reload
systemctl enable --now fund-intelligence.service
systemctl is-active --quiet fund-intelligence.service
