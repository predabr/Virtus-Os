#!/usr/bin/env bash
set -euo pipefail

# Virtus OS Automated ISO Builder (Ubuntu 26.04 LTS + KDE Plasma 6 Wayland)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

# shellcheck source=config.env
source "${SCRIPT_DIR}/config.env"

WORK_DIR="${REPO_ROOT}/work"
CHROOT_DIR="${WORK_DIR}/chroot"
IMAGE_DIR="${WORK_DIR}/image"
DIST_DIR="${REPO_ROOT}/dist"
ISO_PATH="${DIST_DIR}/virtus-os-${OS_VERSION}-${ARCH}.iso"

require_root() {
    if [[ "${EUID}" -ne 0 ]]; then
        echo "Erro: execute como root (ex.: sudo ./build/build-iso.sh)" >&2
        exit 1
    fi
}

require_tools() {
    local tools=("$@")
    if [[ ${#tools[@]} -eq 0 ]]; then
        tools=(debootstrap mksquashfs xorriso grub-mkrescue mformat)
    fi
    local missing=()
    for cmd in "${tools[@]}"; do
        if ! command -v "${cmd}" >/dev/null 2>&1; then
            missing+=("${cmd}")
        fi
    done
    if [[ ${#missing[@]} -gt 0 ]]; then
        echo "Ferramentas ausentes: ${missing[*]} (para mformat, instale: sudo apt install -y mtools)" >&2
        echo "Rode 'make check-build-deps' para ver o comando de instalacao." >&2
        exit 1
    fi
}

cleanup_mounts() {
    set +e
    for mp in "${CHROOT_DIR}/dev/pts" "${CHROOT_DIR}/dev" "${CHROOT_DIR}/proc" "${CHROOT_DIR}/sys" "${CHROOT_DIR}/run"; do
        if mountpoint -q "${mp}" 2>/dev/null; then
            umount -lf "${mp}"
        fi
    done
}
trap cleanup_mounts EXIT

bind_chroot_fs() {
    mount --bind /dev "${CHROOT_DIR}/dev"
    mount --bind /dev/pts "${CHROOT_DIR}/dev/pts"
    mount -t proc none "${CHROOT_DIR}/proc"
    mount -t sysfs none "${CHROOT_DIR}/sys"
    mount -t tmpfs none "${CHROOT_DIR}/run"
}

run_chroot() {
    chroot "${CHROOT_DIR}" /usr/bin/env \
        DEBIAN_FRONTEND=noninteractive \
        LANG=C.UTF-8 \
        "$@"
}

stage1_debootstrap() {
    echo "=== [1/6] Criando base Ubuntu ${UBUNTU_CODENAME} (${ARCH}) ==="
    mkdir -p "${WORK_DIR}" "${DIST_DIR}"
    rm -rf "${CHROOT_DIR}" "${IMAGE_DIR}"
    mkdir -p "${CHROOT_DIR}" "${IMAGE_DIR}"/{casper,boot/grub,isolinux}

    local script_arg=()
    if [[ ! -e "/usr/share/debootstrap/scripts/${UBUNTU_CODENAME}" && -e "/usr/share/debootstrap/scripts/gutsy" ]]; then
        script_arg=(/usr/share/debootstrap/scripts/gutsy)
    fi

    debootstrap --arch="${ARCH}" --variant=minbase "${UBUNTU_CODENAME}" "${CHROOT_DIR}" "${UBUNTU_MIRROR}" "${script_arg[@]}"
}

stage2_apt_setup() {
    echo "=== [2/6] Configurando APT (sem Snap, com multilib i386) ==="
    cat <<EOF > "${CHROOT_DIR}/etc/apt/sources.list"
deb ${UBUNTU_MIRROR} ${UBUNTU_CODENAME} main restricted universe multiverse
deb ${UBUNTU_MIRROR} ${UBUNTU_CODENAME}-updates main restricted universe multiverse
deb http://security.ubuntu.com/ubuntu ${UBUNTU_CODENAME}-security main restricted universe multiverse
EOF

    install -Dm644 "${SCRIPT_DIR}/nosnap.pref" "${CHROOT_DIR}/etc/apt/preferences.d/nosnap.pref"
    cp /etc/resolv.conf "${CHROOT_DIR}/etc/resolv.conf"

    bind_chroot_fs
    run_chroot dpkg --add-architecture i386
    run_chroot apt-get update
}

stage3_install_packages() {
    echo "=== [3/6] Instalando Kernel, Casper, Plasma 6 Wayland e Stack Gamer ==="
    echo "sddm shared/default-x-display-manager select sddm" | run_chroot debconf-set-selections || true
    mapfile -t EXTRA_PKGS < <(grep -Ev '^\s*(#|$)' "${REPO_ROOT}/gaming/packages-apt.list")

    run_chroot apt-get install -y --no-install-recommends \
        linux-image-generic \
        casper \
        systemd-sysv \
        sudo \
        locales \
        "${EXTRA_PKGS[@]}"

    echo "=== [3b/6] Integrando Brave Browser oficial (sem Snap) ==="
    mkdir -p "${CHROOT_DIR}/usr/share/keyrings" "${CHROOT_DIR}/etc/apt/sources.list.d"
    run_chroot curl -fsSLo /usr/share/keyrings/brave-browser-archive-keyring.gpg \
        https://brave-browser-apt-release.s3.brave.com/brave-browser-archive-keyring.gpg
    cat <<'EOF' > "${CHROOT_DIR}/etc/apt/sources.list.d/brave-browser-release.list"
deb [signed-by=/usr/share/keyrings/brave-browser-archive-keyring.gpg arch=amd64] https://brave-browser-apt-release.s3.brave.com/ stable main
EOF
    run_chroot apt-get update
    run_chroot apt-get install -y --no-install-recommends brave-browser
}

stage4_install_virtus_layers() {
    echo "=== [4/6] Aplicando identidade Virtus OS, temas e apps nativos ==="

    # Branding
    cat <<EOF > "${CHROOT_DIR}/etc/os-release"
PRETTY_NAME="${OS_NAME} ${OS_VERSION} (Ubuntu ${UBUNTU_CODENAME})"
NAME="${OS_NAME}"
VERSION_ID="${OS_VERSION}"
VERSION="${OS_VERSION}"
ID=${OS_ID}
ID_LIKE=ubuntu
HOME_URL="https://github.com/predabr/Virtus-Os"
EOF

    # Plasma Color Scheme, Aurorae Traffic Lights, Look-and-Feel, Wallpaper
    mkdir -p "${CHROOT_DIR}/usr/share/color-schemes"
    cp -a "${REPO_ROOT}/theme/plasma/color-schemes/VirtusDark.colors" "${CHROOT_DIR}/usr/share/color-schemes/"

    mkdir -p "${CHROOT_DIR}/usr/share/aurorae/themes"
    cp -a "${REPO_ROOT}/theme/plasma/aurorae/VirtusTrafficLight" "${CHROOT_DIR}/usr/share/aurorae/themes/"

    mkdir -p "${CHROOT_DIR}/usr/share/plasma/look-and-feel"
    cp -a "${REPO_ROOT}/theme/plasma/look-and-feel/org.virtusos.desktop" "${CHROOT_DIR}/usr/share/plasma/look-and-feel/"

    mkdir -p "${CHROOT_DIR}/usr/share/wallpapers"
    cp -a "${REPO_ROOT}/theme/wallpapers/VirtusNeon" "${CHROOT_DIR}/usr/share/wallpapers/"
    if [[ -f "${REPO_ROOT}/theme/assets/virtus-wallpaper.png" ]]; then
        cp -a "${REPO_ROOT}/theme/assets/virtus-wallpaper.png" \
            "${CHROOT_DIR}/usr/share/wallpapers/VirtusNeon/contents/images/1920x1080.png"
    fi

    # Brand & App Icons + Assets
    mkdir -p "${CHROOT_DIR}/usr/share/icons/hicolor/scalable/apps"
    mkdir -p "${CHROOT_DIR}/usr/share/icons/hicolor/128x128/apps"
    mkdir -p "${CHROOT_DIR}/usr/share/icons/hicolor/256x256/apps"
    mkdir -p "${CHROOT_DIR}/usr/share/icons/hicolor/512x512/apps"
    cp -a "${REPO_ROOT}/theme/icons/"*.svg "${CHROOT_DIR}/usr/share/icons/hicolor/scalable/apps/"
    cp -a "${REPO_ROOT}/theme/icons/apps/"*.svg "${CHROOT_DIR}/usr/share/icons/hicolor/scalable/apps/"
    cp -a "${REPO_ROOT}/theme/icons/apps/"*.png "${CHROOT_DIR}/usr/share/icons/hicolor/128x128/apps/" 2>/dev/null || true
    cp -a "${REPO_ROOT}/theme/icons/virtus-os.png" "${CHROOT_DIR}/usr/share/icons/hicolor/512x512/apps/virtus-os.png"
    cp -a "${REPO_ROOT}/theme/icons/virtus-os.png" "${CHROOT_DIR}/usr/share/icons/hicolor/256x256/apps/virtus-os.png"
    mkdir -p "${CHROOT_DIR}/opt/virtus/assets"
    cp -a "${REPO_ROOT}/theme/assets/." "${CHROOT_DIR}/opt/virtus/assets/"
    mkdir -p "${CHROOT_DIR}/opt/virtus/theme/icons"
    cp -a "${REPO_ROOT}/theme/icons/." "${CHROOT_DIR}/opt/virtus/theme/icons/"

    # Locale PT-BR padrão (calendário e menus em português)
    run_chroot locale-gen pt_BR.UTF-8 || true
    cat <<'EOF' > "${CHROOT_DIR}/etc/default/locale"
LANG=pt_BR.UTF-8
LC_TIME=pt_BR.UTF-8
EOF

    # Rede automática DHCP via NetworkManager (Ethernet/Wi-Fi na VM e PC real)
    mkdir -p "${CHROOT_DIR}/etc/netplan" "${CHROOT_DIR}/etc/NetworkManager/conf.d"
    cat <<'EOF' > "${CHROOT_DIR}/etc/netplan/01-network-manager-all.yaml"
network:
  version: 2
  renderer: NetworkManager
EOF
    cat <<'EOF' > "${CHROOT_DIR}/etc/NetworkManager/conf.d/10-virtus-managed.conf"
[keyfile]
unmanaged-devices=none
EOF
    run_chroot systemctl enable NetworkManager.service || true
    run_chroot systemctl enable systemd-resolved.service || true

    # Polkit: permite rodar o instalador Virtus sem travar pedindo senha na sessão Live
    mkdir -p "${CHROOT_DIR}/etc/polkit-1/rules.d"
    cat <<'EOF' > "${CHROOT_DIR}/etc/polkit-1/rules.d/49-virtus-live-installer.rules"
polkit.addRule(function(action, subject) {
    if (subject.user == "virtus" &&
        action.id == "org.freedesktop.policykit.exec" &&
        action.lookup("program") == "/opt/virtus/apps/virtus-installer/install_backend.sh") {
        return polkit.Result.YES;
    }
});
EOF

    # Plymouth & SDDM
    mkdir -p "${CHROOT_DIR}/usr/share/plymouth/themes"
    cp -a "${REPO_ROOT}/theme/plymouth/virtus-boot" "${CHROOT_DIR}/usr/share/plymouth/themes/"
    run_chroot update-alternatives --install /usr/share/plymouth/themes/default.plymouth default.plymouth \
        /usr/share/plymouth/themes/virtus-boot/virtus-boot.plymouth 200 || true

    mkdir -p "${CHROOT_DIR}/usr/share/sddm/themes"
    cp -a "${REPO_ROOT}/theme/sddm/virtus-sddm" "${CHROOT_DIR}/usr/share/sddm/themes/"
    if [[ -f "${REPO_ROOT}/theme/assets/virtus-wallpaper.png" ]]; then
        cp -a "${REPO_ROOT}/theme/assets/virtus-wallpaper.png" \
            "${CHROOT_DIR}/usr/share/sddm/themes/virtus-sddm/background.png"
    fi
    mkdir -p "${CHROOT_DIR}/etc/sddm.conf.d"
    cat <<'EOF' > "${CHROOT_DIR}/etc/sddm.conf.d/virtus.conf"
[Theme]
Current=virtus-sddm

[General]
DisplayServer=wayland
EOF

    # Skel configs (KWin Wayland + Traffic-Light Buttons + GTK3/4 dark)
    cp -a "${REPO_ROOT}/theme/skel/." "${CHROOT_DIR}/etc/skel/"

    # Native Virtus Apps (/opt/virtus) & OTA Updater
    mkdir -p "${CHROOT_DIR}/opt/virtus"
    cp -a "${REPO_ROOT}/apps/." "${CHROOT_DIR}/opt/virtus/apps/"
    printf "%s\n" "${OS_VERSION}" > "${CHROOT_DIR}/opt/virtus/VERSION"
    install -Dm755 "${REPO_ROOT}/build/virtus-update" "${CHROOT_DIR}/usr/local/bin/virtus-update"
    ln -sf /opt/virtus/apps/virtus-store/virtus_store.py "${CHROOT_DIR}/usr/local/bin/virtus-store"
    ln -sf /opt/virtus/apps/virtus-hub/virtus_hub.py "${CHROOT_DIR}/usr/local/bin/virtus-hub"
    ln -sf /opt/virtus/apps/virtus-installer/virtus_installer.py "${CHROOT_DIR}/usr/local/bin/virtus-installer"
    ln -sf /opt/virtus/apps/virtus-welcome/virtus_welcome.py "${CHROOT_DIR}/usr/local/bin/virtus-welcome"
    chmod +x "${CHROOT_DIR}/opt/virtus/apps/virtus-store/virtus_store.py"
    chmod +x "${CHROOT_DIR}/opt/virtus/apps/virtus-hub/virtus_hub.py"
    chmod +x "${CHROOT_DIR}/opt/virtus/apps/virtus-installer/virtus_installer.py"
    chmod +x "${CHROOT_DIR}/opt/virtus/apps/virtus-installer/install_backend.sh"
    chmod +x "${CHROOT_DIR}/opt/virtus/apps/virtus-welcome/virtus_welcome.py"

    install -Dm644 "${REPO_ROOT}/apps/virtus-store/virtus-store.desktop" "${CHROOT_DIR}/usr/share/applications/virtus-store.desktop"
    install -Dm644 "${REPO_ROOT}/apps/virtus-hub/virtus-hub.desktop" "${CHROOT_DIR}/usr/share/applications/virtus-hub.desktop"
    install -Dm644 "${REPO_ROOT}/apps/virtus-installer/virtus-installer.desktop" "${CHROOT_DIR}/usr/share/applications/virtus-installer.desktop"
    install -Dm644 "${REPO_ROOT}/apps/virtus-welcome/virtus-welcome.desktop" "${CHROOT_DIR}/usr/share/applications/virtus-welcome.desktop"
    install -Dm755 "${REPO_ROOT}/apps/virtus-installer/virtus-installer.desktop" "${CHROOT_DIR}/etc/skel/Desktop/virtus-installer.desktop"
    sed -i 's|^Exec=virtus-installer$|Exec=virtus-installer --real-install|' "${CHROOT_DIR}/etc/skel/Desktop/virtus-installer.desktop"
    install -Dm644 "${REPO_ROOT}/apps/virtus-hub/virtus-hub.desktop" "${CHROOT_DIR}/etc/skel/.config/autostart/virtus-hub.desktop"
    install -Dm644 "${REPO_ROOT}/apps/virtus-welcome/virtus-welcome.desktop" "${CHROOT_DIR}/etc/skel/.config/autostart/virtus-welcome.desktop"
    sed -i 's|^Exec=virtus-welcome$|Exec=virtus-welcome --first-boot|' "${CHROOT_DIR}/etc/skel/.config/autostart/virtus-welcome.desktop"
    run_chroot update-desktop-database /usr/share/applications || true
    run_chroot gtk-update-icon-cache -f /usr/share/icons/hicolor || true

    # Gaming layer inside chroot
    mkdir -p "${CHROOT_DIR}/opt/virtus/gaming"
    cp -a "${REPO_ROOT}/gaming/." "${CHROOT_DIR}/opt/virtus/gaming/"
    run_chroot /opt/virtus/gaming/scripts/setup-gaming.sh
}

stage5_user_and_squashfs() {
    echo "=== [5/6] Criando usuário live e empacotando squashfs (zstd) ==="
    run_chroot bash -c "id -u ${LIVE_USER} >/dev/null 2>&1 || useradd -m -s /bin/bash -G sudo,video,audio,render,input ${LIVE_USER}"
    run_chroot bash -c "echo '${LIVE_USER}:${LIVE_USER}' | chpasswd"
    echo "${LIVE_USER} ALL=(ALL) NOPASSWD:ALL" > "${CHROOT_DIR}/etc/sudoers.d/virtus-live"
    chmod 440 "${CHROOT_DIR}/etc/sudoers.d/virtus-live"

    cat <<EOF > "${CHROOT_DIR}/etc/casper.conf"
export USERNAME="${LIVE_USER}"
export USERFULLNAME="Virtus Gamer"
export HOST="virtus-live"
export BUILD_SYSTEM="Ubuntu"
EOF

    mkdir -p "${CHROOT_DIR}/etc/sddm.conf.d"
    cat <<EOF > "${CHROOT_DIR}/etc/sddm.conf.d/live-autologin.conf"
[Autologin]
User=${LIVE_USER}
Session=plasma
EOF

    run_chroot update-initramfs -u -k all
    run_chroot apt-get clean
    rm -rf "${CHROOT_DIR}/tmp/"* "${CHROOT_DIR}/var/lib/apt/lists/"*

    # Extract latest kernel and initrd before unmounting
    local vmlinuz_src initrd_src
    vmlinuz_src="$(ls -1 "${CHROOT_DIR}"/boot/vmlinuz-* | sort -V | tail -n1)"
    initrd_src="$(ls -1 "${CHROOT_DIR}"/boot/initrd.img-* | sort -V | tail -n1)"
    cp "${vmlinuz_src}" "${IMAGE_DIR}/casper/vmlinuz"
    cp "${initrd_src}" "${IMAGE_DIR}/casper/initrd"
    chmod 644 "${IMAGE_DIR}/casper/vmlinuz" "${IMAGE_DIR}/casper/initrd"

    cleanup_mounts

    mksquashfs "${CHROOT_DIR}" "${IMAGE_DIR}/casper/filesystem.squashfs" -comp zstd -Xcompression-level 12 -noappend
    printf "%s" "$(du -sx --block-size=1 "${CHROOT_DIR}" | cut -f1)" > "${IMAGE_DIR}/casper/filesystem.size"
}

stage6_build_iso() {
    echo "=== [6/6] Gerando ISO híbrida (UEFI + BIOS): ${ISO_PATH} ==="
    if [[ ! -f "${IMAGE_DIR}/casper/filesystem.squashfs" ]]; then
        echo "Erro: ${IMAGE_DIR}/casper/filesystem.squashfs não encontrado." >&2
        exit 1
    fi
    mkdir -p "${DIST_DIR}" "${IMAGE_DIR}/boot/grub"
    cat <<EOF > "${IMAGE_DIR}/boot/grub/grub.cfg"
set default="0"
set timeout=5

menuentry "${OS_NAME} ${OS_VERSION} (Live Gamer)" {
    linux /casper/vmlinuz boot=casper quiet splash ---
    initrd /casper/initrd
}

menuentry "${OS_NAME} ${OS_VERSION} (Modo Seguro)" {
    linux /casper/vmlinuz boot=casper nomodeset ---
    initrd /casper/initrd
}
EOF

    grub-mkrescue -o "${ISO_PATH}" "${IMAGE_DIR}" -- -volid "${ISO_VOLUME_ID}"
    (cd "${DIST_DIR}" && sha256sum "$(basename "${ISO_PATH}")" > SHA256SUMS)
    echo "ISO criada com sucesso: ${ISO_PATH}"
    echo "SHA256SUMS gerado em ${DIST_DIR}/SHA256SUMS:"
    cat "${DIST_DIR}/SHA256SUMS"
}

main() {
    local mode="${1:-full}"
    require_root
    case "${mode}" in
        --iso-only)
            require_tools grub-mkrescue xorriso mformat
            stage6_build_iso
            ;;
        --resume-layers)
            require_tools debootstrap mksquashfs xorriso grub-mkrescue mformat
            if [[ ! -d "${CHROOT_DIR}/etc" ]]; then
                echo "Erro: chroot não encontrado em ${CHROOT_DIR}. Rode 'make iso' completo." >&2
                exit 1
            fi
            bind_chroot_fs
            cp /etc/resolv.conf "${CHROOT_DIR}/etc/resolv.conf"
            run_chroot apt-get update
            stage3_install_packages
            stage4_install_virtus_layers
            stage5_user_and_squashfs
            stage6_build_iso
            ;;
        *)
            require_tools debootstrap mksquashfs xorriso grub-mkrescue mformat
            stage1_debootstrap
            stage2_apt_setup
            stage3_install_packages
            stage4_install_virtus_layers
            stage5_user_and_squashfs
            stage6_build_iso
            ;;
    esac
}

main "$@"
