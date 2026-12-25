#!/bin/bash
set -e

sudo -v
sudo groupadd -f input
sudo usermod -aG input "$USER"

sudo tee /etc/udev/rules.d/99-autof-roblox-input.rules >/dev/null <<'RULE'
KERNEL=="event*", SUBSYSTEM=="input", MODE="0660", GROUP="input"
RULE

sudo udevadm control --reload-rules
sudo udevadm trigger

mkdir -p ~/.config/autostart
cat > ~/.config/autostart/autof-roblox.desktop <<EOF
[Desktop Entry]
Type=Application
Name=Auto F Roblox
Exec=$HOME/Downloads/AutoF-Roblox-Global --background
Terminal=false
X-GNOME-Autostart-enabled=true
EOF

chmod +x ~/.config/autostart/autof-roblox.desktop

echo "Configuração concluída. Saia e entre novamente na sessão para ativar a permissão de teclado."
