"""Disk inspection, hardware/network probes, and metadata for the Virtus OS Installer."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import platform
import re
import socket
import subprocess
import time


@dataclass(frozen=True)
class PartitionInfo:
    name: str
    size_gb: float
    fstype: str
    label: str
    mountpoint: str


@dataclass(frozen=True)
class DiskInfo:
    device: str
    model: str
    size_gb: float
    transport: str
    removable: bool
    partitions: tuple[PartitionInfo, ...] = ()


@dataclass(frozen=True)
class HardwareSummary:
    cpu: str
    gpu: str
    ram_gb: float
    is_uefi: bool
    has_vulkan: bool
    kernel: str


@dataclass(frozen=True)
class WifiNetwork:
    ssid: str
    signal: int
    security: str
    in_use: bool


@dataclass(frozen=True)
class NetworkStatus:
    connected: bool
    iface_type: str
    iface_name: str
    connection_name: str
    ip_addr: str


@dataclass(frozen=True)
class StarterApp:
    app_id: str
    name: str
    tagline: str
    icon_name: str
    color: str
    profiles: tuple[str, ...]


@dataclass(frozen=True)
class InstallProfile:
    key: str
    title: str
    badge: str
    size_label: str
    description: str


@dataclass(frozen=True)
class DesktopEnvOption:
    key: str
    title: str
    badge: str
    ram_label: str
    icon_name: str
    sddm_session: str
    description: str


DESKTOP_ENVIRONMENTS: tuple[DesktopEnvOption, ...] = (
    DesktopEnvOption(
        key="kde",
        title="KDE Plasma 6 Wayland",
        badge="Padrão • Estilo LordOS",
        ram_label="~650 MB RAM",
        icon_name="preferences-desktop-theme-symbolic",
        sddm_session="plasma",
        description="Base oficial do Virtus OS: barra superior clean, dock flutuante, animações suaves e controles vermelho/amarelo/verde.",
    ),
    DesktopEnvOption(
        key="gnome",
        title="GNOME 51 Minimalista",
        badge="Busca Central",
        ram_label="~780 MB RAM",
        icon_name="view-grid-symbolic",
        sddm_session="gnome",
        description="Fluxo limpo e moderno com busca central instantânea ao apertar Super e áreas de trabalho fluidas.",
    ),
    DesktopEnvOption(
        key="hyprland",
        title="Hyprland (Tiling Wayland)",
        badge="Animações 120Hz",
        ram_label="~320 MB RAM",
        icon_name="view-dual-symbolic",
        sddm_session="hyprland",
        description="Compositor Wayland ultra-rápido com janelas em mosaico automático, Waybar, Wofi e terminal Kitty.",
    ),
    DesktopEnvOption(
        key="xfce",
        title="XFCE 4.20",
        badge="Clássico & Leve",
        ram_label="~420 MB RAM",
        icon_name="computer-symbolic",
        sddm_session="xfce",
        description="Área de trabalho tradicional, super estável e leve, ideal para máximo desempenho sem distrações.",
    ),
    DesktopEnvOption(
        key="lxqt",
        title="LXQt",
        badge="Ultra Leve",
        ram_label="~260 MB RAM",
        icon_name="utilities-system-monitor-symbolic",
        sddm_session="lxqt",
        description="Consumo mínimo de memória RAM e CPU para PCs modestos, notebooks antigos ou setups competitivos.",
    ),
)


LANGUAGES: tuple[tuple[str, str], ...] = (
    ("pt_BR.UTF-8", "Português (Brasil)"),
    ("en_US.UTF-8", "English (United States)"),
    ("es_ES.UTF-8", "Español"),
)

KEYBOARDS: tuple[tuple[str, str, str], ...] = (
    ("br", "Português (Brasil ABNT2)", "ABNT2 • ç / ~ / ´ / ^"),
    ("br-abnt2", "Português (Brasil ABNT2 Alt)", "ABNT2 Alt • acento morto"),
    ("us", "English (US Internacional)", "US Intl • alt-gr + c = ç"),
)

TIMEZONES: tuple[str, ...] = (
    "America/Sao_Paulo",
    "America/Fortaleza",
    "America/Manaus",
    "America/New_York",
    "Europe/Lisbon",
    "UTC",
)

INSTALL_PROFILES: tuple[InstallProfile, ...] = (
    InstallProfile(
        key="gamer",
        title="Gamer Completo",
        badge="Recomendado",
        size_label="~14 GB",
        description="GameMode, MangoHud, Gamescope, Vulkan, ZRAM, Virtus Store, Hub e atalhos para Steam, Luxmc e Sober.",
    ),
    InstallProfile(
        key="creator",
        title="Criador & Streamer",
        badge="Multimídia",
        size_label="~16 GB",
        description="Base Gamer completa com foco extra em captura de tela, OBS Studio, PipeWire baixa latência e codecs.",
    ),
    InstallProfile(
        key="minimal",
        title="Minimalista Turbo",
        badge="Ultra Leve",
        size_label="~8 GB",
        description="Apenas KDE Plasma 6 Wayland, navegador, driver de vídeo, Virtus Store e Virtus Hub — zero excesso.",
    ),
)

STARTER_APPS: tuple[StarterApp, ...] = (
    StarterApp("luxmc", "Luxmc", "Launcher Minecraft", "luxmc", "#2563EB", ("gamer", "creator", "minimal")),
    StarterApp("steam", "Steam", "Jogos & Proton", "steam", "#1B2838", ("gamer", "creator")),
    StarterApp("sober", "Sober", "Roblox no Linux", "sober", "#10B981", ("gamer",)),
    StarterApp("heroic", "Heroic", "Epic, GOG & Amazon", "heroic", "#6366F1", ("gamer",)),
    StarterApp("obs", "OBS Studio", "Lives & Gravação", "obs", "#334155", ("creator",)),
    StarterApp("vesktop", "Vesktop", "Discord Wayland", "vesktop", "#5865F2", ("gamer", "creator")),
    StarterApp("mangohud", "MangoHud", "Overlay de FPS", "mangohud", "#F97316", ("gamer", "creator")),
    StarterApp("protonup", "ProtonUp-Qt", "Proton-GE Manager", "wine", "#8B5CF6", ("gamer",)),
)

AVATAR_PRESETS: tuple[tuple[str, str, str], ...] = (
    ("V", "Virtus", "#4F46E5"),
    ("G", "Safira", "#2563EB"),
    ("X", "Esmeralda", "#10B981"),
    ("N", "Ciano", "#0891B2"),
    ("R", "Rubi", "#E11D48"),
    ("A", "Âmbar", "#D97706"),
)

INSTALL_SLIDES: tuple[tuple[str, str, str, str], ...] = (
    (
        "virtus-os",
        "Desempenho Puro desde o 1º Boot",
        "Mesa Vulkan, GameMode, Gamescope, kernel tunado (TCP BBR + vm.max_map_count) e ZRAM chegam prontos para você jogar sem configurar nada.",
        "",
    ),
    (
        "luxmc",
        "Virtus Store + Luxmc & Flathub",
        "Seu launcher Luxmc em destaque junto ao Flathub e 46+ pacotes .deb nativos — com zero Snap travando a inicialização.",
        "luxmc-showcase.jpg",
    ),
    (
        "virtus-hub",
        "Virtus Hub: Telemetria & Tuning ao Vivo",
        "Acompanhe CPU, GPU, VRAM e temperaturas em tempo real, ajuste MangoHud e troque o visual do sistema em um clique.",
        "",
    ),
    (
        "virtus-store",
        "KDE Plasma 6 Wayland Minimalista",
        "Vidro fosco, barra superior limpa com apps em segundo plano, dock flutuante centralizado e controles vermelho, amarelo e verde.",
        "",
    ),
)

_PREV_CPU: tuple[int, int] | None = None


def is_live_iso() -> bool:
    """Return True only when running inside the booted Virtus OS Live ISO."""
    for p in (
        Path("/cdrom/casper/filesystem.squashfs"),
        Path("/run/live/medium/casper/filesystem.squashfs"),
    ):
        if p.exists():
            return True
    return False


def _parse_partitions(children: list[dict]) -> tuple[PartitionInfo, ...]:
    parts: list[PartitionInfo] = []
    for ch in children:
        ptype = str(ch.get("type") or "")
        if ptype != "part":
            continue
        size_b = int(ch.get("size") or 0)
        parts.append(
            PartitionInfo(
                name=f"/dev/{ch.get('name', '')}",
                size_gb=round(size_b / (1024**3), 1),
                fstype=str(ch.get("fstype") or "livre").lower(),
                label=str(ch.get("label") or "").strip(),
                mountpoint=str(ch.get("mountpoint") or "").strip(),
            )
        )
    return tuple(parts)


def detect_disks() -> list[DiskInfo]:
    """Read real physical block devices and their partitions via lsblk (read-only)."""
    try:
        proc = subprocess.run(
            ["lsblk", "-J", "-b", "-o", "NAME,SIZE,MODEL,TRAN,RM,TYPE,FSTYPE,MOUNTPOINT,LABEL"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0:
            data = json.loads(proc.stdout)
            disks: list[DiskInfo] = []
            for dev in data.get("blockdevices", []):
                if dev.get("type") != "disk":
                    continue
                name = str(dev.get("name") or "")
                if name.startswith(("fd", "sr", "loop", "zram", "ram")):
                    continue
                size_bytes = int(dev.get("size") or 0)
                if size_bytes < 4 * (1024**3):
                    continue
                raw_model = str(dev.get("model") or "").strip()
                model = raw_model or ("Disco Virtual SSD VirtIO" if name.startswith("vd") else "Disco SATA/NVMe")
                tran = str(
                    dev.get("tran")
                    or ("nvme" if "nvme" in name else ("virtio" if name.startswith("vd") else "sata"))
                ).upper()
                rm = bool(dev.get("rm", False))
                parts = _parse_partitions(dev.get("children") or [])
                disks.append(
                    DiskInfo(
                        device=f"/dev/{name}",
                        model=model,
                        size_gb=round(size_bytes / (1024**3), 1),
                        transport=tran,
                        removable=rm,
                        partitions=parts,
                    )
                )
            if disks:
                return disks
    except Exception:
        pass

    return [
        DiskInfo(
            device="/dev/nvme0n1",
            model="Virtus Virtual NVMe SSD (Simulação)",
            size_gb=512.0,
            transport="NVME",
            removable=False,
            partitions=(
                PartitionInfo("/dev/nvme0n1p1", 0.5, "vfat", "EFI", "/boot/efi"),
                PartitionInfo("/dev/nvme0n1p2", 511.5, "ext4", "VirtusOS", "/"),
            ),
        )
    ]


def _shorten_cpu(raw: str) -> str:
    s = re.sub(r"\(R\)|\(TM\)|with Radeon Graphics|CPU @ .*|\d+-Core Processor", "", raw, flags=re.IGNORECASE)
    return " ".join(s.split()) or "Processador x86_64"


def _shorten_gpu(raw: str) -> str:
    brackets = re.findall(r"\[([^\]]+)\]", raw)
    for b in reversed(brackets):
        if "AMD" not in b and "NVIDIA" not in b and len(b) > 4:
            return b.split("/")[0].strip()
    if brackets:
        return brackets[-1].split("/")[0].strip()
    return raw[:44]


def detect_hardware_summary() -> HardwareSummary:
    """Collect a compact, fast hardware readiness summary (read-only)."""
    cpu = "Processador x86_64"
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                cpu = _shorten_cpu(line.split(":", 1)[1].strip())
                break
    except OSError:
        pass

    ram_gb = 16.0
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MemTotal:"):
                kb = int(line.split()[1])
                ram_gb = round(kb / (1024 * 1024), 1)
                break
    except OSError:
        pass

    gpu = "GPU Integrada / Vulkan"
    try:
        p = subprocess.run(["lspci"], capture_output=True, text=True, timeout=2, check=False)
        if p.returncode == 0:
            vga_lines = [ln for ln in p.stdout.splitlines() if "VGA" in ln or "3D" in ln or "Display" in ln]
            if vga_lines:
                discrete = [ln for ln in vga_lines if any(k in ln for k in ("Navi", "Radeon RX", "GeForce", "RTX", "Arc"))]
                chosen = discrete[0] if discrete else vga_lines[0]
                desc = chosen.split(":", 2)[-1].strip()
                gpu = _shorten_gpu(desc)
    except Exception:
        pass

    is_uefi = Path("/sys/firmware/efi").exists()
    icd_dir = Path("/usr/share/vulkan/icd.d")
    has_vulkan = icd_dir.exists() and any(icd_dir.glob("*.json"))
    kernel = platform.release().split("-")[0]

    return HardwareSummary(
        cpu=cpu,
        gpu=gpu,
        ram_gb=ram_gb,
        is_uefi=is_uefi,
        has_vulkan=has_vulkan,
        kernel=kernel,
    )


def detect_network_status() -> NetworkStatus:
    """Inspect active Ethernet or Wi-Fi connection without root."""
    ip_map: dict[str, str] = {}
    try:
        ip_p = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True, timeout=2, check=False)
        if ip_p.returncode == 0:
            for ln in ip_p.stdout.splitlines():
                parts = ln.split()
                if len(parts) >= 4 and parts[1] != "lo":
                    ip_map[parts[1]] = parts[3].split("/")[0]
    except Exception:
        pass

    try:
        p = subprocess.run(
            ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "dev"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if p.returncode == 0:
            fallback: NetworkStatus | None = None
            for ln in p.stdout.splitlines():
                cols = ln.split(":", 3)
                if len(cols) < 4:
                    continue
                dev, itype, state, conn = cols
                if itype not in ("ethernet", "wifi"):
                    continue
                if state == "connected":
                    return NetworkStatus(
                        connected=True,
                        iface_type="Wi-Fi" if itype == "wifi" else "Cabo (Ethernet)",
                        iface_name=dev,
                        connection_name=conn or "Conectado",
                        ip_addr=ip_map.get(dev, "DHCP"),
                    )
                if fallback is None:
                    fallback = NetworkStatus(
                        connected=False,
                        iface_type="Wi-Fi" if itype == "wifi" else "Ethernet",
                        iface_name=dev,
                        connection_name="Desconectado",
                        ip_addr="-",
                    )
            if fallback is not None:
                return fallback
    except Exception:
        pass

    for dev, addr in ip_map.items():
        return NetworkStatus(True, "Rede Local", dev, "Conectado", addr)

    return NetworkStatus(False, "Offline", "-", "Sem conexão ativa", "-")


def scan_wifi_networks() -> list[WifiNetwork]:
    """List nearby Wi-Fi SSIDs via nmcli (read-only)."""
    nets: list[WifiNetwork] = []
    seen: set[str] = set()
    try:
        p = subprocess.run(
            ["nmcli", "-t", "-f", "SSID,SIGNAL,SECURITY,IN-USE", "dev", "wifi", "list"],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
        if p.returncode == 0:
            for ln in p.stdout.splitlines():
                cols = ln.split(":")
                if len(cols) < 4:
                    continue
                ssid = cols[0].strip()
                if not ssid or ssid in seen:
                    continue
                seen.add(ssid)
                try:
                    sig = int(cols[1])
                except ValueError:
                    sig = 0
                sec = cols[2].strip() or "Aberta"
                in_use = cols[3].strip() == "*"
                nets.append(WifiNetwork(ssid=ssid, signal=sig, security=sec, in_use=in_use))
    except Exception:
        pass
    nets.sort(key=lambda n: (not n.in_use, -n.signal))
    return nets[:6]


def test_internet_latency() -> tuple[bool, str]:
    """Perform a fast non-blocking TCP handshake latency probe to 1.1.1.1:443."""
    t0 = time.monotonic()
    try:
        with socket.create_connection(("1.1.1.1", 443), timeout=2.0):
            ms = max(1, int((time.monotonic() - t0) * 1000))
            return True, f"Online • {ms} ms (Flathub & APT prontos)"
    except OSError:
        return False, "Sem acesso externo — instalação offline funcionará normalmente"


def read_live_mini_metrics() -> tuple[int, str, str]:
    """Lightweight host telemetry sample (CPU %, RAM GB, temp) for Live Desktop topbar."""
    global _PREV_CPU
    cpu_pct = 8
    try:
        first = Path("/proc/stat").read_text(encoding="utf-8", errors="ignore").splitlines()[0].split()
        vals = [int(x) for x in first[1:8]]
        idle = vals[3] + vals[4]
        total = sum(vals)
        if _PREV_CPU is not None:
            prev_idle, prev_total = _PREV_CPU
            dt = total - prev_total
            di = idle - prev_idle
            if dt > 0:
                cpu_pct = max(1, min(100, int(round(100.0 * (1.0 - di / dt)))))
        _PREV_CPU = (idle, total)
    except Exception:
        pass

    ram_txt = "RAM 4.2 GB"
    try:
        mem: dict[str, int] = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith(("MemTotal:", "MemAvailable:")):
                k, v = line.split(":", 1)
                mem[k] = int(v.strip().split()[0])
        if "MemTotal" in mem and "MemAvailable" in mem:
            used_gb = (mem["MemTotal"] - mem["MemAvailable"]) / (1024 * 1024)
            ram_txt = f"RAM {used_gb:.1f} GB"
    except Exception:
        pass

    temp_txt = "39°C"
    try:
        for hw in Path("/sys/class/hwmon").glob("hwmon*"):
            name_f = hw / "name"
            if not name_f.exists():
                continue
            chip = name_f.read_text(encoding="utf-8", errors="ignore").strip().lower()
            if any(k in chip for k in ("k10temp", "coretemp", "zenpower", "amdgpu")):
                tfile = hw / "temp1_input"
                if tfile.exists():
                    deg = int(tfile.read_text().strip()) // 1000
                    if 15 < deg < 115:
                        temp_txt = f"{deg}°C"
                        break
    except Exception:
        pass

    os.sync  # no-op lint guard
    return cpu_pct, ram_txt, temp_txt
