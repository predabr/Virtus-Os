#!/usr/bin/env bash
set -euo pipefail

# Virtus OS — Plug-and-play gaming configuration script (runs inside chroot or live host)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GAMING_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

echo "[virtus-gaming] Habilitando arquitetura i386 (necessária para Steam/Wine/Proton)..."
dpkg --add-architecture i386 || true

echo "[virtus-gaming] Instalando sysctl gamer..."
install -Dm644 "${GAMING_ROOT}/sysctl/99-virtus-gaming.conf" /etc/sysctl.d/99-virtus-gaming.conf

echo "[virtus-gaming] Instalando configuração Feral GameMode..."
install -Dm644 "${GAMING_ROOT}/gamemode/gamemode.ini" /etc/gamemode.ini

echo "[virtus-gaming] Configurando zram para resposta rápida..."
cat <<'EOF' > /etc/default/zramswap
ALGO=zstd
PERCENT=25
PRIORITY=100
EOF

if command -v flatpak >/dev/null 2>&1; then
    echo "[virtus-gaming] Configurando repositório Flathub..."
    flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo || true
fi

echo "[virtus-gaming] Instalando helper virtus-gpu-setup..."
cat <<'EOF' > /usr/local/bin/virtus-gpu-setup
#!/usr/bin/env bash
set -euo pipefail
if lspci | grep -qi "nvidia"; then
    echo "GPU NVIDIA detectada. Recomendado instalar driver proprietário:"
    echo "  sudo ubuntu-drivers autoinstall"
else
    echo "GPU AMD/Intel detectada: drivers Mesa Vulkan Plug-and-Play já ativos!"
fi
EOF
chmod +x /usr/local/bin/virtus-gpu-setup

echo "[virtus-gaming] Camada gamer configurada com sucesso."
