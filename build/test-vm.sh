#!/usr/bin/env bash
set -euo pipefail

# Virtus OS QEMU/KVM Test Runner
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

# shellcheck source=config.env
source "${SCRIPT_DIR}/config.env"

BOOT_MODE="cdrom"
ISO_PATH="${REPO_ROOT}/dist/virtus-os-${OS_VERSION}-${ARCH}.iso"
VM_DISK="${XDG_CACHE_HOME:-${HOME}/.cache}/virtus-os/virtus-vm-disk.qcow2"

for arg in "$@"; do
    case "${arg}" in
        --boot-disk)
            BOOT_MODE="disk"
            ;;
        *)
            ISO_PATH="${arg}"
            ;;
    esac
done

if [[ "${BOOT_MODE}" == "cdrom" && ! -f "${ISO_PATH}" ]]; then
    echo "Erro: ISO não encontrada em ${ISO_PATH}" >&2
    echo "Gere a ISO primeiro com: make iso" >&2
    exit 1
fi

if ! command -v qemu-system-x86_64 >/dev/null 2>&1; then
    echo "Erro: qemu-system-x86_64 não encontrado. Rode 'make check-build-deps'." >&2
    exit 1
fi

if [[ ! -f "${VM_DISK}" ]]; then
    if command -v qemu-img >/dev/null 2>&1; then
        mkdir -p "$(dirname "${VM_DISK}")"
        echo "Criando disco virtual sparse de 32 GB em ${VM_DISK}..."
        qemu-img create -f qcow2 "${VM_DISK}" 32G >/dev/null
    else
        echo "Aviso: qemu-img ausente; VM iniciará sem disco virtual para testar instalação."
    fi
fi

KVM_FLAGS=()
if [[ -r /dev/kvm && -w /dev/kvm ]]; then
    KVM_FLAGS=(-enable-kvm -cpu host)
else
    echo "Aviso: /dev/kvm indisponível, executando sem aceleração KVM."
    KVM_FLAGS=(-cpu max)
fi

OVMF_CODE=""
for candidate in \
    /usr/share/OVMF/OVMF_CODE_4M.fd \
    /usr/share/OVMF/OVMF_CODE.fd \
    /usr/share/edk2/ovmf/OVMF_CODE.fd; do
    if [[ -f "${candidate}" ]]; then
        OVMF_CODE="${candidate}"
        break
    fi
done

UEFI_FLAGS=()
if [[ -n "${OVMF_CODE}" ]]; then
    UEFI_FLAGS=(-drive "if=pflash,format=raw,readonly=on,file=${OVMF_CODE}")
fi

MEM_MB=4096
TOTAL_KB=$(awk '/MemTotal/ {print $2}' /proc/meminfo 2>/dev/null || echo 0)
if [[ "${TOTAL_KB}" -ge 15000000 ]]; then
    MEM_MB=6144
fi

DISK_FLAGS=()
if [[ -f "${VM_DISK}" ]]; then
    DISK_FLAGS=(-drive "file=${VM_DISK},format=qcow2,if=virtio")
fi

BOOT_FLAGS=(-cdrom "${ISO_PATH}" -boot order=d)
if [[ "${BOOT_MODE}" == "disk" ]]; then
    if [[ ! -f "${VM_DISK}" ]]; then
        echo "Erro: disco virtual ${VM_DISK} ainda não existe." >&2
        exit 1
    fi
    BOOT_FLAGS=(-boot order=c)
fi

DISPLAY_ARG="gtk"
if [[ "${VIRTUS_VM_GL:-0}" == "1" ]]; then
    DISPLAY_ARG="gtk,gl=on"
fi

VCPUS=4
HOST_CORES=$(nproc 2>/dev/null || echo 4)
if [[ "${HOST_CORES}" -ge 8 ]]; then
    VCPUS=6
fi

echo "Iniciando ${OS_NAME} em QEMU (${MEM_MB} MB RAM, ${VCPUS} vCPUs, modo ${BOOT_MODE})..."
exec qemu-system-x86_64 \
    -name "${OS_NAME} VM" \
    -machine q35 \
    "${KVM_FLAGS[@]}" \
    "${UEFI_FLAGS[@]}" \
    -m "${MEM_MB}" \
    -smp "${VCPUS}" \
    "${DISK_FLAGS[@]}" \
    "${BOOT_FLAGS[@]}" \
    -device virtio-vga,xres=1280,yres=800 \
    -display "${DISPLAY_ARG}" \
    -netdev user,id=net0 \
    -device virtio-net-pci,netdev=net0 \
    -audiodev pa,id=snd0 \
    -device ich9-intel-hda \
    -device hda-output,audiodev=snd0 \
    -usb -device usb-tablet
