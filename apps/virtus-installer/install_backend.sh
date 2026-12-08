#!/usr/bin/env bash
set -euo pipefail

# Virtus OS Real Live ISO Installation Engine
# Invoked via pkexec only when booted from the Live ISO with --real-install.

TARGET_DISK="${1:-}"
FS_TYPE="${2:-ext4}"
LOCALE="${3:-pt_BR.UTF-8}"
KB_LAYOUT="${4:-br}"
TIMEZONE="${5:-America/Sao_Paulo}"
HOSTNAME="${6:-virtus-pc}"
FULL_NAME="${7:-Jogador Virtus}"
USERNAME="${8:-virtus}"
PASSWORD="${9:-virtus}"
AUTOLOGIN="${10:-1}"
PROFILE="${11:-gamer}"
INSTALL_STRATEGY="${12:-erase}"
DESKTOP_ENV="${13:-kde}"

if [[ "${EUID}" -ne 0 ]]; then
    echo "ERRO: execute como root (via pkexec)." >&2
    exit 1
fi

SQUASHFS=""
for cand in /cdrom/casper/filesystem.squashfs /run/live/medium/casper/filesystem.squashfs; do
    if [[ -f "${cand}" ]]; then
        SQUASHFS="${cand}"
        break
    fi
done

if [[ -z "${SQUASHFS}" ]]; then
    echo "ERRO: filesystem.squashfs não encontrado (não está rodando na Live ISO)." >&2
    exit 1
fi

if [[ -z "${TARGET_DISK}" || ! -b "${TARGET_DISK}" ]]; then
    echo "ERRO: disco alvo inválido: '${TARGET_DISK}'." >&2
    exit 1
fi

emit() {
    echo "PROGRESS:${1}:${2}"
}

emit 3 "Iniciando instalação (${PROFILE} • modo ${INSTALL_STRATEGY})..."
emit 5 "Criando tabela de partições GPT em ${TARGET_DISK}..."
wipefs -af "${TARGET_DISK}"
parted -s "${TARGET_DISK}" mklabel gpt
parted -s "${TARGET_DISK}" mkpart ESP fat32 1MiB 513MiB
parted -s "${TARGET_DISK}" set 1 esp on
parted -s "${TARGET_DISK}" mkpart primary "${FS_TYPE}" 513MiB 100%

partprobe "${TARGET_DISK}"
sleep 2

if [[ "${TARGET_DISK}" == *"nvme"* || "${TARGET_DISK}" == *"mmcblk"* ]]; then
    EFI_PART="${TARGET_DISK}p1"
    ROOT_PART="${TARGET_DISK}p2"
else
    EFI_PART="${TARGET_DISK}1"
    ROOT_PART="${TARGET_DISK}2"
fi

emit 15 "Formatando partições EFI (FAT32) e Sistema (${FS_TYPE})..."
mkfs.vfat -F32 -n VIRTUS_EFI "${EFI_PART}"
if [[ "${FS_TYPE}" == "btrfs" ]]; then
    mkfs.btrfs -f -L VIRTUS_OS "${ROOT_PART}"
else
    mkfs.ext4 -F -L VIRTUS_OS "${ROOT_PART}"
fi

TARGET_MNT="/mnt/virtus-target"
mkdir -p "${TARGET_MNT}"
mount "${ROOT_PART}" "${TARGET_MNT}"
mkdir -p "${TARGET_MNT}/boot/efi"
mount "${EFI_PART}" "${TARGET_MNT}/boot/efi"

emit 30 "Copiando Virtus OS para o disco..."
unsquashfs -f -d "${TARGET_MNT}" "${SQUASHFS}"

emit 65 "Gerando fstab e configurando idioma/fuso horário..."
EFI_UUID=$(blkid -s UUID -o value "${EFI_PART}")
ROOT_UUID=$(blkid -s UUID -o value "${ROOT_PART}")
cat <<EOF > "${TARGET_MNT}/etc/fstab"
UUID=${ROOT_UUID} / ${FS_TYPE} defaults,noatime 0 1
UUID=${EFI_UUID} /boot/efi vfat umask=0077 0 1
EOF

echo "${HOSTNAME}" > "${TARGET_MNT}/etc/hostname"
ln -sf "/usr/share/zoneinfo/${TIMEZONE}" "${TARGET_MNT}/etc/localtime"

mount --bind /dev "${TARGET_MNT}/dev"
mount --bind /dev/pts "${TARGET_MNT}/dev/pts"
mount -t proc none "${TARGET_MNT}/proc"
mount -t sysfs none "${TARGET_MNT}/sys"
mount -t efivarfs efivarfs "${TARGET_MNT}/sys/firmware/efi/efivars" 2>/dev/null || true

cleanup() {
    set +e
    umount -lf "${TARGET_MNT}/sys/firmware/efi/efivars" 2>/dev/null
    umount -lf "${TARGET_MNT}/dev/pts" "${TARGET_MNT}/dev" "${TARGET_MNT}/proc" "${TARGET_MNT}/sys" "${TARGET_MNT}/boot/efi" "${TARGET_MNT}" 2>/dev/null
}
trap cleanup EXIT

emit 72 "Configurando ambiente gráfico (${DESKTOP_ENV})..."
SDDM_SESSION="plasma"
if [[ "${DESKTOP_ENV}" != "kde" ]]; then
    if [[ -f /etc/resolv.conf ]]; then
        cp /etc/resolv.conf "${TARGET_MNT}/etc/resolv.conf" || true
    fi
    if chroot "${TARGET_MNT}" env DEBIAN_FRONTEND=noninteractive apt-get update; then
        case "${DESKTOP_ENV}" in
            gnome)
                chroot "${TARGET_MNT}" env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
                    gnome-shell gnome-session xdg-desktop-portal-gnome || true
                SDDM_SESSION="gnome"
                ;;
            hyprland)
                chroot "${TARGET_MNT}" env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
                    hyprland waybar wofi kitty xdg-desktop-portal-hyprland \
                    || chroot "${TARGET_MNT}" env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends hyprland kitty || true
                SDDM_SESSION="hyprland"
                ;;
            xfce)
                chroot "${TARGET_MNT}" env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
                    xfce4 xfce4-goodies \
                    || chroot "${TARGET_MNT}" env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends xfce4 || true
                SDDM_SESSION="xfce"
                ;;
            lxqt)
                chroot "${TARGET_MNT}" env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends lxqt || true
                SDDM_SESSION="lxqt"
                ;;
        esac
        chroot "${TARGET_MNT}" apt-get clean || true
    else
        echo "Sem rede para baixar ${DESKTOP_ENV}; mantendo KDE Plasma 6 padrão."
    fi

    # Resolve valid session name or fall back safely to plasma
    resolved_session=""
    for cand in "${SDDM_SESSION}" "${SDDM_SESSION}-wayland" "ubuntu"; do
        if [[ "${cand}" == "ubuntu" && "${SDDM_SESSION}" != "gnome" ]]; then
            continue
        fi
        if [[ -f "${TARGET_MNT}/usr/share/wayland-sessions/${cand}.desktop" || -f "${TARGET_MNT}/usr/share/xsessions/${cand}.desktop" ]]; then
            resolved_session="${cand}"
            break
        fi
    done
    if [[ -n "${resolved_session}" ]]; then
        SDDM_SESSION="${resolved_session}"
    else
        echo "Sessão para ${DESKTOP_ENV} indisponível offline; usando KDE Plasma 6."
        SDDM_SESSION="plasma"
    fi
fi

emit 78 "Criando usuário ${USERNAME}..."
chroot "${TARGET_MNT}" locale-gen "${LOCALE}" || true
chroot "${TARGET_MNT}" useradd -m -s /bin/bash -c "${FULL_NAME}" -G sudo,video,audio,render,input "${USERNAME}" || true
echo "${USERNAME}:${PASSWORD}" | chroot "${TARGET_MNT}" chpasswd
chroot "${TARGET_MNT}" localectl set-keymap "${KB_LAYOUT}" || true

mkdir -p "${TARGET_MNT}/etc/sddm.conf.d"
rm -f "${TARGET_MNT}/etc/sddm.conf.d/live-autologin.conf"
if [[ "${AUTOLOGIN}" == "1" ]]; then
    cat <<EOF > "${TARGET_MNT}/etc/sddm.conf.d/autologin.conf"
[Autologin]
User=${USERNAME}
Session=${SDDM_SESSION}
EOF
fi

emit 90 "Instalando bootloader GRUB (UEFI Secure Boot)..."
chroot "${TARGET_MNT}" grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=virtusos --uefi-secure-boot --recheck \
    || chroot "${TARGET_MNT}" grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=virtusos --recheck
chroot "${TARGET_MNT}" update-grub

emit 100 "Virtus OS instalado com sucesso!"
