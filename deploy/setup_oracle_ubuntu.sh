#!/usr/bin/env bash
set -euo pipefail

# Oracle Cloud Always Free (Ubuntu 22.04 / 24.04) 24x7 Deployment Script
# Usage: bash deploy/setup_oracle_ubuntu.sh

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "[1/4] Updating packages & checking Python 3..."
sudo apt-get update -y
sudo apt-get install -y python3

echo "[2/4] Opening Ubuntu firewall ports (8765 HTTP, 80, 443)..."
if command -v ufw >/dev/null 2>&1; then
  sudo ufw allow 8765/tcp || true
  sudo ufw allow 80/tcp || true
  sudo ufw allow 443/tcp || true
fi
if command -v iptables >/dev/null 2>&1; then
  sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 8765 -j ACCEPT || true
  sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT || true
  sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT || true
fi

echo "[3/4] Installing systemd service (cbse-exam)..."
SERVICE_FILE="/etc/systemd/system/cbse-exam.service"
sed "s|/home/ubuntu/cbse-10-paper-generator|${APP_DIR}|g; s|User=ubuntu|User=${USER}|g" \
  "${APP_DIR}/deploy/cbse-exam.service" | sudo tee "${SERVICE_FILE}" >/dev/null

sudo systemctl daemon-reload
sudo systemctl enable cbse-exam
sudo systemctl restart cbse-exam

echo "[4/4] Done! Service status:"
sudo systemctl status cbse-exam --no-pager -l
echo ""
echo "IMPORTANT: In Oracle Cloud Console -> VCN -> Subnet -> Security List,"
echo "add Ingress Rules for TCP port 8765 (and 80/443 if using Nginx/Caddy HTTPS)."
echo "Teacher Admin URL:  http://<YOUR_ORACLE_PUBLIC_IP>:8765/admin  (Default PIN: 2026)"
echo "Student Portal URL: http://<YOUR_ORACLE_PUBLIC_IP>:8765/student"
