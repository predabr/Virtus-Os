"""Real-time hardware telemetry, PipeWire audio, displays, gamepads, and MangoHud utilities."""

from __future__ import annotations

import os
import platform
import re
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from gi.repository import GLib


@dataclass(frozen=True)
class GamingCheck:
    name: str
    detail: str
    ready: bool


@dataclass(frozen=True)
class GpuDriverStatus:
    vendor: str
    gpu_name: str
    active_driver: str
    vulkan_ready: bool
    multilib_vulkan: bool
    recommended_pkg: str
    summary: str


@dataclass(frozen=True)
class StaticHardwareInfo:
    cpu_model: str
    cpu_cores: int
    ram_total_gb: float
    gpu_summary: str
    gpu_vendor: str
    kernel_release: str
    session_type: str
    desktop_env: str
    os_pretty_name: str
    checks: tuple[GamingCheck, ...]


@dataclass(frozen=True)
class LiveTelemetry:
    cpu_pct: float
    cpu_mhz: int
    cpu_temp_c: float | None
    gpu_pct: float | None
    vram_used_gb: float | None
    vram_total_gb: float | None
    gpu_temp_c: float | None
    ram_used_gb: float
    ram_total_gb: float
    ram_pct: float
    swap_used_gb: float
    swap_total_gb: float
    disk_used_gb: float
    disk_total_gb: float
    disk_pct: float
    net_rx_kbps: float
    net_tx_kbps: float


@dataclass(frozen=True)
class ProcessEntry:
    pid: int
    name: str
    cpu_pct: float
    ram_mb: float


@dataclass(frozen=True)
class AutostartEntry:
    name: str
    exec_cmd: str
    path: Path
    enabled: bool


@dataclass(frozen=True)
class LauncherEntry:
    name: str
    app_id: str
    installed: bool
    launch_cmd: tuple[str, ...]
    icon_name: str = ""
    icon_url: str = ""


@dataclass(frozen=True)
class DisplayInfo:
    connector: str
    resolution: str
    refresh_hz: str
    primary: bool = False


@dataclass(frozen=True)
class AudioState:
    available: bool
    sink_name: str
    sink_vol_pct: int
    sink_muted: bool
    source_vol_pct: int
    source_muted: bool


@dataclass
class MangoHudSettings:
    enabled: bool = True
    fps: bool = True
    frametime: bool = True
    temps: bool = True
    vram: bool = True
    fps_limit: int = 0
    position: str = "top-left"
    font_size: int = 22
    bg_alpha: float = 0.45


def _read_cpu_model_and_cores() -> tuple[str, int]:
    model = platform.processor() or "x86_64 CPU"
    cores = os.cpu_count() or 1
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                model = line.split(":", 1)[1].strip()
                break
    return model, cores


def _read_ram_total_gb() -> float:
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MemTotal:"):
                kb = int(line.split()[1])
                return round(kb / (1024 * 1024), 1)
    return 0.0


def _read_gpu_summary() -> tuple[str, str]:
    lspci = shutil.which("lspci")
    if not lspci:
        return "GPU não detectada (lspci ausente)", "unknown"
    try:
        proc = subprocess.run([lspci], capture_output=True, text=True, timeout=5, check=False)
        gpus = [
            line.split(": ", 1)[1].strip()
            for line in proc.stdout.splitlines()
            if any(tag in line for tag in ("VGA compatible controller", "3D controller", "Display controller"))
        ]
        if gpus:
            joined = " + ".join(gpus)
            low = joined.lower()
            vendor = (
                "nvidia"
                if "nvidia" in low
                else ("amd" if "amd" in low or "radeon" in low else ("intel" if "intel" in low else "unknown"))
            )
            return joined, vendor
    except Exception:
        pass
    return "GPU padrão", "unknown"


def _read_os_pretty_name() -> str:
    os_release = Path("/etc/os-release")
    if os_release.exists():
        for line in os_release.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    return "Virtus OS"


def _has_flathub() -> bool:
    flatpak = shutil.which("flatpak")
    if not flatpak:
        return False
    try:
        proc = subprocess.run([flatpak, "remotes"], capture_output=True, text=True, timeout=5, check=False)
        return "flathub" in proc.stdout.lower()
    except Exception:
        return False


def collect_static_hardware() -> StaticHardwareInfo:
    cpu_model, cpu_cores = _read_cpu_model_and_cores()
    gpu_summary, gpu_vendor = _read_gpu_summary()
    nvidia_driver_ok = shutil.which("nvidia-smi") is not None

    mesa_ok = (
        Path("/usr/lib/x86_64-linux-gnu/libvulkan_radeon.so").exists()
        or Path("/usr/lib/x86_64-linux-gnu/libvulkan_intel.so").exists()
        or Path("/usr/share/vulkan/icd.d").exists()
    )

    checks = (
        GamingCheck(
            name="Vulkan Runtime",
            detail="Renderização moderna para Proton/DXVK/VKD3D",
            ready=shutil.which("vulkaninfo") is not None or Path("/usr/lib/x86_64-linux-gnu/libvulkan.so.1").exists(),
        ),
        GamingCheck(
            name="Driver de Vídeo",
            detail="Driver proprietário NVIDIA ativo" if gpu_vendor == "nvidia" else "Mesa Vulkan Plug-and-Play (AMD/Intel)",
            ready=(nvidia_driver_ok if gpu_vendor == "nvidia" else mesa_ok),
        ),
        GamingCheck(
            name="Feral GameMode",
            detail="Governor de performance e prioridade de CPU/IO",
            ready=shutil.which("gamemoded") is not None,
        ),
        GamingCheck(
            name="MangoHud Overlay",
            detail="Overlay de FPS, frametime e temperaturas em tempo real",
            ready=shutil.which("mangohud") is not None,
        ),
        GamingCheck(
            name="Gamescope Micro-Compositor",
            detail="Upscaling FSR, HDR e trava de resolução para jogos",
            ready=shutil.which("gamescope") is not None,
        ),
        GamingCheck(
            name="Flatpak + Flathub",
            detail="Loja pronta para instalar jogos e launchers sem Snap",
            ready=_has_flathub(),
        ),
    )

    return StaticHardwareInfo(
        cpu_model=cpu_model,
        cpu_cores=cpu_cores,
        ram_total_gb=_read_ram_total_gb(),
        gpu_summary=gpu_summary,
        gpu_vendor=gpu_vendor,
        kernel_release=platform.release(),
        session_type=os.environ.get("XDG_SESSION_TYPE", "wayland").upper(),
        desktop_env=os.environ.get("XDG_CURRENT_DESKTOP", "KDE Plasma"),
        os_pretty_name=_read_os_pretty_name(),
        checks=checks,
    )


def _read_hwmon_temps() -> dict[str, float]:
    temps: dict[str, float] = {}
    hwmon_root = Path("/sys/class/hwmon")
    if not hwmon_root.exists():
        return temps
    for entry in sorted(hwmon_root.iterdir()):
        name_file = entry / "name"
        temp_file = entry / "temp1_input"
        if not name_file.exists() or not temp_file.exists():
            continue
        try:
            name = name_file.read_text(encoding="utf-8").strip().lower()
            milli = int(temp_file.read_text(encoding="utf-8").strip())
            temps[name] = round(milli / 1000.0, 1)
        except Exception:
            continue
    return temps


class LiveTelemetrySampler:
    """Stateful real-time CPU, GPU, RAM, Disk, and Network sampler."""

    def __init__(self) -> None:
        self._prev_cpu: tuple[int, int] | None = None
        self._prev_net: tuple[int, int, float] | None = None

    def _sample_cpu_pct(self) -> float:
        stat_file = Path("/proc/stat")
        if not stat_file.exists():
            return 0.0
        for line in stat_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("cpu "):
                parts = [int(x) for x in line.split()[1:9]]
                idle = parts[3] + (parts[4] if len(parts) > 4 else 0)
                total = sum(parts)
                if self._prev_cpu is None:
                    self._prev_cpu = (total, idle)
                    return 0.0
                prev_total, prev_idle = self._prev_cpu
                self._prev_cpu = (total, idle)
                dt = total - prev_total
                di = idle - prev_idle
                if dt <= 0:
                    return 0.0
                return round(max(0.0, min(100.0, (1.0 - di / dt) * 100.0)), 1)
        return 0.0

    def _sample_cpu_mhz(self) -> int:
        cpuinfo = Path("/proc/cpuinfo")
        if not cpuinfo.exists():
            return 0
        freqs: list[float] = []
        for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.lower().startswith("cpu mhz"):
                try:
                    freqs.append(float(line.split(":", 1)[1].strip()))
                except Exception:
                    pass
        return int(sum(freqs) / len(freqs)) if freqs else 0

    def _sample_gpu(self, temps: dict[str, float]) -> tuple[float | None, float | None, float | None, float | None]:
        drm_root = Path("/sys/class/drm")
        if drm_root.exists():
            for card in sorted(drm_root.glob("card*/device")):
                busy_p = card / "gpu_busy_percent"
                vram_u = card / "mem_info_vram_used"
                vram_t = card / "mem_info_vram_total"
                if busy_p.exists():
                    try:
                        busy = float(busy_p.read_text(encoding="utf-8").strip())
                        used_gb = round(int(vram_u.read_text().strip()) / (1024**3), 2) if vram_u.exists() else None
                        total_gb = round(int(vram_t.read_text().strip()) / (1024**3), 1) if vram_t.exists() else None
                        return busy, used_gb, total_gb, temps.get("amdgpu")
                    except Exception:
                        pass

        smi = shutil.which("nvidia-smi")
        if smi:
            try:
                proc = subprocess.run(
                    [smi, "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu", "--format=csv,noheader,nounits"],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    check=False,
                )
                line = proc.stdout.strip().splitlines()[0]
                util, m_used, m_tot, temp = [float(x.strip()) for x in line.split(",")]
                return util, round(m_used / 1024.0, 2), round(m_tot / 1024.0, 1), temp
            except Exception:
                pass

        return None, None, None, temps.get("amdgpu")

    def _sample_net_kbps(self) -> tuple[float, float]:
        net_dev = Path("/proc/net/dev")
        if not net_dev.exists():
            return 0.0, 0.0
        rx_total = 0
        tx_total = 0
        for line in net_dev.read_text(encoding="utf-8", errors="ignore").splitlines()[2:]:
            if ":" not in line:
                continue
            iface, data = line.split(":", 1)
            if iface.strip() == "lo":
                continue
            cols = data.split()
            if len(cols) >= 9:
                rx_total += int(cols[0])
                tx_total += int(cols[8])
        now = time.monotonic()
        if self._prev_net is None:
            self._prev_net = (rx_total, tx_total, now)
            return 0.0, 0.0
        prx, ptx, ptime = self._prev_net
        self._prev_net = (rx_total, tx_total, now)
        dt = max(0.1, now - ptime)
        rx_kbps = max(0.0, (rx_total - prx) / 1024.0 / dt)
        tx_kbps = max(0.0, (tx_total - ptx) / 1024.0 / dt)
        return round(rx_kbps, 1), round(tx_kbps, 1)

    def sample(self) -> LiveTelemetry:
        cpu_pct = self._sample_cpu_pct()
        cpu_mhz = self._sample_cpu_mhz()
        temps = _read_hwmon_temps()
        cpu_temp = temps.get("k10temp") or temps.get("coretemp") or temps.get("zenpower") or temps.get("acpitz")
        gpu_pct, vram_used, vram_total, gpu_temp = self._sample_gpu(temps)

        mem_map: dict[str, int] = {}
        meminfo = Path("/proc/meminfo")
        if meminfo.exists():
            for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    num = v.strip().split()[0]
                    if num.isdigit():
                        mem_map[k] = int(num)

        mem_total_kb = mem_map.get("MemTotal", 1)
        mem_avail_kb = mem_map.get("MemAvailable", 0)
        mem_used_kb = max(0, mem_total_kb - mem_avail_kb)
        ram_total_gb = round(mem_total_kb / (1024 * 1024), 1)
        ram_used_gb = round(mem_used_kb / (1024 * 1024), 1)
        ram_pct = round((mem_used_kb / mem_total_kb) * 100.0, 1)

        swap_total_kb = mem_map.get("SwapTotal", 0)
        swap_free_kb = mem_map.get("SwapFree", 0)
        swap_total_gb = round(swap_total_kb / (1024 * 1024), 1)
        swap_used_gb = round(max(0, swap_total_kb - swap_free_kb) / (1024 * 1024), 1)

        du = shutil.disk_usage("/")
        disk_total_gb = round(du.total / (1024**3), 1)
        disk_used_gb = round(du.used / (1024**3), 1)
        disk_pct = round((du.used / max(1, du.total)) * 100.0, 1)

        rx_kbps, tx_kbps = self._sample_net_kbps()

        return LiveTelemetry(
            cpu_pct=cpu_pct,
            cpu_mhz=cpu_mhz,
            cpu_temp_c=cpu_temp,
            gpu_pct=gpu_pct,
            vram_used_gb=vram_used,
            vram_total_gb=vram_total,
            gpu_temp_c=gpu_temp,
            ram_used_gb=ram_used_gb,
            ram_total_gb=ram_total_gb,
            ram_pct=ram_pct,
            swap_used_gb=swap_used_gb,
            swap_total_gb=swap_total_gb,
            disk_used_gb=disk_used_gb,
            disk_total_gb=disk_total_gb,
            disk_pct=disk_pct,
            net_rx_kbps=rx_kbps,
            net_tx_kbps=tx_kbps,
        )


def get_power_profile() -> str | None:
    bin_path = shutil.which("powerprofilesctl")
    if not bin_path:
        return None
    try:
        proc = subprocess.run([bin_path, "get"], capture_output=True, text=True, timeout=3, check=False)
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return None


def set_power_profile(profile: str) -> tuple[bool, str]:
    bin_path = shutil.which("powerprofilesctl")
    if not bin_path:
        return False, "powerprofilesctl não instalado neste sistema."
    try:
        proc = subprocess.run([bin_path, "set", profile], capture_output=True, text=True, timeout=5, check=False)
        if proc.returncode == 0:
            return True, f"Perfil de energia alterado para '{profile}'."
        return False, proc.stderr.strip() or "Falha ao alterar perfil."
    except Exception as exc:
        return False, str(exc)


def list_top_processes(limit: int = 10, sort_by: str = "cpu") -> list[ProcessEntry]:
    ps_bin = shutil.which("ps")
    if not ps_bin:
        return []
    sort_key = "-rss" if sort_by == "ram" else "-pcpu"
    try:
        proc = subprocess.run(
            [ps_bin, "-eo", "pid,comm,pcpu,rss", f"--sort={sort_key}"],
            capture_output=True,
            text=True,
            timeout=4,
            check=False,
        )
        entries: list[ProcessEntry] = []
        for line in proc.stdout.splitlines()[1:]:
            cols = line.split(None, 3)
            if len(cols) < 4:
                continue
            pid = int(cols[0])
            name = cols[1]
            cpu = float(cols[2])
            ram_mb = round(int(cols[3]) / 1024.0, 1)
            entries.append(ProcessEntry(pid=pid, name=name, cpu_pct=cpu, ram_mb=ram_mb))
            if len(entries) >= limit:
                break
        return entries
    except Exception:
        return []


def list_autostart_apps() -> list[AutostartEntry]:
    autostart_dir = Path.home() / ".config" / "autostart"
    if not autostart_dir.exists():
        return []
    entries: list[AutostartEntry] = []
    for df in sorted(autostart_dir.glob("*.desktop")):
        name = df.stem
        exec_cmd = ""
        hidden = False
        try:
            for line in df.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("Name=") and name == df.stem:
                    name = line.split("=", 1)[1].strip()
                elif line.startswith("Exec="):
                    exec_cmd = line.split("=", 1)[1].strip()
                elif line.startswith("Hidden="):
                    hidden = line.split("=", 1)[1].strip().lower() == "true"
            entries.append(AutostartEntry(name=name, exec_cmd=exec_cmd, path=df, enabled=not hidden))
        except Exception:
            continue
    return entries


def set_autostart_enabled(path: Path, enabled: bool) -> bool:
    if not path.exists():
        return False
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        out: list[str] = []
        found = False
        val = "false" if enabled else "true"
        for line in lines:
            if line.startswith("Hidden="):
                out.append(f"Hidden={val}")
                found = True
            else:
                out.append(line)
        if not found:
            out.append(f"Hidden={val}")
        path.write_text("\n".join(out) + "\n", encoding="utf-8")
        return True
    except Exception:
        return False


def detect_proton_ge_versions() -> list[str]:
    roots = (
        Path.home() / ".steam" / "root" / "compatibilitytools.d",
        Path.home() / ".local" / "share" / "Steam" / "compatibilitytools.d",
        Path.home() / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam" / "compatibilitytools.d",
    )
    found: list[str] = []
    seen: set[str] = set()
    for root in roots:
        if not root.exists():
            continue
        for item in sorted(root.iterdir()):
            if item.is_dir() and item.name not in seen:
                seen.add(item.name)
                found.append(item.name)
    return found


def detect_installed_launchers() -> list[LauncherEntry]:
    flatpak_ids: set[str] = set()
    fp = shutil.which("flatpak")
    if fp:
        try:
            proc = subprocess.run([fp, "list", "--app", "--columns=application"], capture_output=True, text=True, timeout=5, check=False)
            flatpak_ids = {l.strip() for l in proc.stdout.splitlines() if l.strip()}
        except Exception:
            pass

    # (Display name, Flathub ID, Native binary, local icon name, fallback CDN icon URL)
    specs = (
        (
            "Luxmc (Minecraft)",
            "luxmc",
            "luxmc",
            "luxmc",
            "",
        ),
        (
            "Steam",
            "com.valvesoftware.Steam",
            "steam",
            "",
            "https://dl.flathub.org/media/com/valvesoftware/Steam/71bd4338705ac5f74c133bfbaacaa3d8/icons/128x128/com.valvesoftware.Steam.png",
        ),
        (
            "Sober (Roblox)",
            "org.vinegarhq.Sober",
            "sober",
            "",
            "https://dl.flathub.org/media/org/vinegarhq/Sober/c03b22f4ee6abe2a92b5ab30186843ca/icons/128x128/org.vinegarhq.Sober.png",
        ),
        (
            "Heroic Games",
            "com.heroicgameslauncher.hgl",
            "heroic",
            "",
            "https://dl.flathub.org/media/com/heroicgameslauncher/hgl/f7d8c1f875e4012d937e75b91a91cd3d/icons/128x128/com.heroicgameslauncher.hgl.png",
        ),
        (
            "Lutris",
            "net.lutris.Lutris",
            "lutris",
            "",
            "https://dl.flathub.org/media/net/lutris/Lutris/16f18e6b4f3d168d9b8f8c4cb7044a39/icons/128x128/net.lutris.Lutris.png",
        ),
        (
            "RetroArch",
            "org.libretro.RetroArch",
            "retroarch",
            "",
            "https://dl.flathub.org/media/org/libretro/RetroArch/8b7c8b85c946033b419b0b6e448e95b8/icons/128x128/org.libretro.RetroArch.png",
        ),
    )

    results: list[LauncherEntry] = []
    for label, app_id, native_bin, iname, iurl in specs:
        if app_id in flatpak_ids and fp:
            results.append(LauncherEntry(label, app_id, True, (fp, "run", app_id), iname, iurl))
        elif shutil.which(native_bin):
            results.append(LauncherEntry(label, app_id, True, (native_bin,), iname, iurl))
        else:
            results.append(LauncherEntry(label, app_id, False, (), iname, iurl))
    return results


def detect_displays() -> list[DisplayInfo]:
    displays: list[DisplayInfo] = []
    # Check xrandr first for active refresh rates
    xrandr = shutil.which("xrandr")
    if xrandr:
        try:
            proc = subprocess.run([xrandr, "--current"], capture_output=True, text=True, timeout=4, check=False)
            cur_conn = ""
            cur_primary = False
            for line in proc.stdout.splitlines():
                if " connected" in line:
                    parts = line.split()
                    cur_conn = parts[0]
                    cur_primary = "primary" in parts
                elif cur_conn and "*" in line:
                    cols = line.split()
                    res = cols[0]
                    hz_match = re.search(r"(\d+\.\d+)\*", line)
                    hz = f"{float(hz_match.group(1)):.0f} Hz" if hz_match else "60 Hz"
                    displays.append(DisplayInfo(cur_conn, res, hz, cur_primary))
                    cur_conn = ""
        except Exception:
            pass

    if displays:
        return displays

    drm_root = Path("/sys/class/drm")
    if drm_root.exists():
        for status_file in sorted(drm_root.glob("card*-*/status")):
            try:
                if status_file.read_text(encoding="utf-8").strip() != "connected":
                    continue
                conn_dir = status_file.parent
                modes_file = conn_dir / "modes"
                res = modes_file.read_text(encoding="utf-8").splitlines()[0].strip() if modes_file.exists() else "Auto"
                displays.append(DisplayInfo(conn_dir.name, res, "Wayland Auto", len(displays) == 0))
            except Exception:
                continue
    return displays


def get_audio_state() -> AudioState:
    wpctl = shutil.which("wpctl")
    if not wpctl:
        return AudioState(False, "PipeWire indisponível", 75, False, 75, False)
    try:
        sink_out = subprocess.run([wpctl, "get-volume", "@DEFAULT_AUDIO_SINK@"], capture_output=True, text=True, timeout=3, check=False).stdout
        src_out = subprocess.run([wpctl, "get-volume", "@DEFAULT_AUDIO_SOURCE@"], capture_output=True, text=True, timeout=3, check=False).stdout
        m_sink = re.search(r"Volume:\s*([0-9.]+)", sink_out)
        m_src = re.search(r"Volume:\s*([0-9.]+)", src_out)
        sink_pct = int(round(float(m_sink.group(1)) * 100)) if m_sink else 75
        src_pct = int(round(float(m_src.group(1)) * 100)) if m_src else 75
        sink_muted = "[MUTED]" in sink_out
        src_muted = "[MUTED]" in src_out

        # Friendly sink name
        sink_name = "Saída Padrão (PipeWire)"
        insp = subprocess.run([wpctl, "inspect", "@DEFAULT_AUDIO_SINK@"], capture_output=True, text=True, timeout=3, check=False).stdout
        for line in insp.splitlines():
            if "node.description" in line and "=" in line:
                sink_name = line.split("=", 1)[1].strip().strip('"')
                break
        return AudioState(True, sink_name, min(150, sink_pct), sink_muted, min(150, src_pct), src_muted)
    except Exception:
        return AudioState(False, "PipeWire", 75, False, 75, False)


def set_sink_volume(pct: int) -> None:
    wpctl = shutil.which("wpctl")
    if wpctl:
        vol = max(0.0, min(1.5, pct / 100.0))
        subprocess.run([wpctl, "set-volume", "@DEFAULT_AUDIO_SINK@", f"{vol:.2f}"], check=False, timeout=2)


def toggle_sink_mute() -> None:
    wpctl = shutil.which("wpctl")
    if wpctl:
        subprocess.run([wpctl, "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"], check=False, timeout=2)


def set_source_volume(pct: int) -> None:
    wpctl = shutil.which("wpctl")
    if wpctl:
        vol = max(0.0, min(1.5, pct / 100.0))
        subprocess.run([wpctl, "set-volume", "@DEFAULT_AUDIO_SOURCE@", f"{vol:.2f}"], check=False, timeout=2)


def toggle_source_mute() -> None:
    wpctl = shutil.which("wpctl")
    if wpctl:
        subprocess.run([wpctl, "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"], check=False, timeout=2)


def detect_gamepads() -> list[str]:
    found: list[str] = []
    input_sys = Path("/sys/class/input")
    if input_sys.exists():
        for js in sorted(input_sys.glob("js*")):
            name_p = js / "device" / "name"
            if name_p.exists():
                try:
                    found.append(name_p.read_text(encoding="utf-8", errors="ignore").strip())
                except Exception:
                    found.append(js.name)
    return found


def get_bluetooth_status() -> str:
    bt = shutil.which("bluetoothctl")
    if not bt:
        return "Bluetooth indisponível"
    try:
        proc = subprocess.run([bt, "show"], capture_output=True, text=True, timeout=3, check=False)
        if proc.returncode != 0 or not proc.stdout.strip():
            return "Nenhum adaptador Bluetooth ativo"
        powered = "Powered: yes" in proc.stdout
        return "Adaptador Bluetooth ligado" if powered else "Adaptador Bluetooth desligado"
    except Exception:
        return "Bluetooth"


MANGOHUD_CONF_PATH = Path.home() / ".config" / "MangoHud" / "MangoHud.conf"


def read_mangohud_settings() -> MangoHudSettings:
    s = MangoHudSettings()
    if not MANGOHUD_CONF_PATH.exists():
        return s
    text = MANGOHUD_CONF_PATH.read_text(encoding="utf-8", errors="ignore")
    lines = {l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith("#")}
    s.enabled = "no_display" not in lines
    s.fps = "fps" in lines or "full" in lines
    s.frametime = "frametime" in lines or "full" in lines
    s.temps = ("cpu_temp" in lines or "gpu_temp" in lines or "full" in lines)
    s.vram = ("vram" in lines or "full" in lines)
    for line in lines:
        if line.startswith("fps_limit="):
            try:
                s.fps_limit = int(line.split("=", 1)[1])
            except Exception:
                pass
        elif line.startswith("position="):
            s.position = line.split("=", 1)[1]
        elif line.startswith("font_size="):
            try:
                s.font_size = int(line.split("=", 1)[1])
            except Exception:
                pass
        elif line.startswith("background_alpha="):
            try:
                s.bg_alpha = float(line.split("=", 1)[1])
            except Exception:
                pass
    return s


def write_mangohud_settings(s: MangoHudSettings) -> None:
    MANGOHUD_CONF_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not s.enabled:
        MANGOHUD_CONF_PATH.write_text("# Desativado pelo Virtus Hub\nno_display\n", encoding="utf-8")
        return
    lines = ["# Gerado pelo Virtus Hub MangoHud Studio"]
    if s.fps:
        lines.append("fps")
    if s.frametime:
        lines.append("frametime")
    if s.temps:
        lines.extend(["cpu_stats", "cpu_temp", "gpu_stats", "gpu_temp"])
    if s.vram:
        lines.extend(["vram", "ram"])
    if s.fps_limit > 0:
        lines.append(f"fps_limit={s.fps_limit}")
    lines.append(f"position={s.position}")
    lines.append(f"font_size={s.font_size}")
    lines.append(f"background_alpha={s.bg_alpha:.2f}")
    MANGOHUD_CONF_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _dir_size_mb(path: Path) -> float:
    if not path.exists():
        return 0.0
    total = 0
    for p in path.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
            except Exception:
                pass
    return round(total / (1024 * 1024), 1)


def get_user_cache_stats() -> dict[str, float]:
    store_cache = Path.home() / ".cache" / "virtus-store"
    thumbs_cache = Path.home() / ".cache" / "thumbnails"
    s_mb = _dir_size_mb(store_cache)
    t_mb = _dir_size_mb(thumbs_cache)
    return {
        "store_mb": s_mb,
        "thumbnails_mb": t_mb,
        "total_mb": round(s_mb + t_mb, 1),
    }


def clear_safe_user_caches() -> float:
    before = get_user_cache_stats()["total_mb"]
    for target in (
        Path.home() / ".cache" / "virtus-store",
        Path.home() / ".cache" / "thumbnails",
    ):
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
    return before


@dataclass(frozen=True)
class GamerKitItem:
    id: str
    name: str
    category: str  # "Launchers" | "Emuladores" | "Ferramentas"
    source: str    # "flatpak" | "deb"
    summary: str
    icon_name: str
    flathub_id: str
    native_bin: str = ""
    essential: bool = False


GARUDA_GAMER_KIT: tuple[GamerKitItem, ...] = (
    GamerKitItem("luxmc", "Luxmc", "Launchers", "deb", "Launcher Linux-first para Minecraft", "luxmc", "", "luxmc", True),
    GamerKitItem("com.valvesoftware.Steam", "Steam", "Launchers", "flatpak", "Jogos PC + Steam Play / Proton", "", "com.valvesoftware.Steam", "steam", True),
    GamerKitItem("org.vinegarhq.Sober", "Sober (Roblox)", "Launchers", "flatpak", "Roblox nativo no Wayland", "", "org.vinegarhq.Sober", "sober", True),
    GamerKitItem("com.heroicgameslauncher.hgl", "Heroic Games", "Launchers", "flatpak", "Epic Games, GOG e Amazon Games", "", "com.heroicgameslauncher.hgl", "heroic", True),
    GamerKitItem("net.lutris.Lutris", "Lutris", "Launchers", "flatpak", "Battle.net, EA App, Ubisoft e Wine", "", "net.lutris.Lutris", "lutris", False),
    GamerKitItem("com.usebottles.bottles", "Bottles", "Launchers", "flatpak", "Prefixos Windows isolados", "", "com.usebottles.bottles", "bottles", False),
    GamerKitItem("org.libretro.RetroArch", "RetroArch", "Emuladores", "flatpak", "Emulação retrô com shaders CRT", "", "org.libretro.RetroArch", "retroarch", False),
    GamerKitItem("net.pcsx2.PCSX2", "PCSX2", "Emuladores", "flatpak", "Emulador de PlayStation 2 em 4K", "", "net.pcsx2.PCSX2", "pcsx2", False),
    GamerKitItem("org.DolphinEmu.dolphin-emu", "Dolphin", "Emuladores", "flatpak", "GameCube e Wii com Vulkan", "", "org.DolphinEmu.dolphin-emu", "dolphin-emu", False),
    GamerKitItem("net.rpcs3.RPCS3", "RPCS3", "Emuladores", "flatpak", "Emulador de PlayStation 3", "", "net.rpcs3.RPCS3", "rpcs3", False),
    GamerKitItem("gamemode", "Feral GameMode", "Ferramentas", "deb", "Governor de CPU e prioridade I/O", "gamemode", "", "gamemoded", True),
    GamerKitItem("mangohud", "MangoHud", "Ferramentas", "deb", "Overlay de FPS e temperaturas", "mangohud", "", "mangohud", True),
    GamerKitItem("gamescope", "Gamescope", "Ferramentas", "deb", "Micro-compositor FSR / HDR", "gamescope", "", "gamescope", True),
    GamerKitItem("net.davidotek.pupgui2", "ProtonUp-Qt", "Ferramentas", "flatpak", "Baixar Proton-GE em 1 clique", "", "net.davidotek.pupgui2", "", True),
    GamerKitItem("dev.vencord.Vesktop", "Vesktop", "Ferramentas", "flatpak", "Discord com áudio no Wayland", "", "dev.vencord.Vesktop", "vesktop", False),
    GamerKitItem("com.obsproject.Studio", "OBS Studio", "Ferramentas", "flatpak", "Gravação e stream com VAAPI/NVENC", "", "com.obsproject.Studio", "obs", False),
    GamerKitItem("piper", "Piper", "Ferramentas", "deb", "Configurar DPI e botões de mouse gamer", "piper", "", "piper", False),
    GamerKitItem("org.openrgb.OpenRGB", "OpenRGB", "Ferramentas", "flatpak", "Controle de RGB do PC e periféricos", "", "org.openrgb.OpenRGB", "openrgb", False),
)


def detect_gamer_kit_installed() -> set[str]:
    """Return set of GARUDA_GAMER_KIT item IDs currently installed on this system."""
    installed: set[str] = set()
    fp = shutil.which("flatpak")
    fp_apps: set[str] = set()
    if fp:
        try:
            proc = subprocess.run([fp, "list", "--app", "--columns=application"], capture_output=True, text=True, timeout=5, check=False)
            fp_apps = {l.strip() for l in proc.stdout.splitlines() if l.strip()}
        except Exception:
            pass

    dq = shutil.which("dpkg-query")
    deb_names = [it.id for it in GARUDA_GAMER_KIT if it.source == "deb"]
    deb_installed: set[str] = set()
    if dq and deb_names:
        try:
            proc = subprocess.run([dq, "-W", "-f=${Package}\t${Status}\n", *deb_names], capture_output=True, text=True, timeout=5, check=False)
            for line in proc.stdout.splitlines():
                parts = line.split("\t")
                if len(parts) >= 2 and "install ok installed" in parts[1]:
                    deb_installed.add(parts[0].strip())
        except Exception:
            pass

    for it in GARUDA_GAMER_KIT:
        if it.id in fp_apps or it.id in deb_installed or (it.native_bin and shutil.which(it.native_bin)):
            installed.add(it.id)
    return installed


def read_sysctl_gaming_status() -> list[tuple[str, str, str, bool]]:
    """Inspect live kernel sysctl & ZRAM parameters relevant to gaming."""
    checks = (
        ("vm.max_map_count", "/proc/sys/vm/max_map_count", "Ideal: ≥ 1048576 (jogos modernos/Proton)", lambda v: int(v) >= 1048576),
        ("vm.swappiness", "/proc/sys/vm/swappiness", "Ideal: ≤ 20 (mantém jogos na RAM)", lambda v: int(v) <= 20),
        ("net.ipv4.tcp_congestion_control", "/proc/sys/net/ipv4/tcp_congestion_control", "Ideal: bbr (menor latência de rede)", lambda v: v.strip().lower() == "bbr"),
        ("kernel.split_lock_mitigate", "/proc/sys/kernel/split_lock_mitigate", "Ideal: 0 (evita micro-stutter no Wine)", lambda v: v.strip() == "0"),
    )
    out: list[tuple[str, str, str, bool]] = []
    for key, path_str, note, pred in checks:
        p = Path(path_str)
        val = "N/A"
        ok = False
        if p.exists():
            try:
                val = p.read_text(encoding="utf-8").strip()
                ok = bool(pred(val))
            except Exception:
                pass
        out.append((key, val, note, ok))

    zram_active = Path("/dev/zram0").exists()
    out.append(("zram-swap", "Ativo" if zram_active else "Padrão", "Compressão de RAM ultrarrápida", zram_active))
    return out


def run_ping_test_async(host: str, callback: Callable[[str, bool], None]) -> None:
    def worker() -> None:
        ping_bin = shutil.which("ping")
        if not ping_bin:
            GLib.idle_add(callback, "Comando ping indisponível", False)
            return
        try:
            proc = subprocess.run([ping_bin, "-c", "3", "-W", "2", host], capture_output=True, text=True, timeout=8, check=False)
            if proc.returncode != 0:
                GLib.idle_add(callback, f"Sem resposta de {host}", False)
                return
            m = re.search(r"min/avg/max[^=]*=\s*[0-9.]+/([0-9.]+)/", proc.stdout)
            loss_m = re.search(r"(\d+)%\s*packet loss", proc.stdout)
            avg_ms = m.group(1) if m else "?"
            loss = loss_m.group(1) if loss_m else "0"
            GLib.idle_add(callback, f"Ping médio {host}: {avg_ms} ms ({loss}% perda)", True)
        except Exception as exc:
            GLib.idle_add(callback, str(exc), False)

    threading.Thread(target=worker, daemon=True).start()


def detect_gpu_driver_status() -> GpuDriverStatus:
    """Inspect real GPU vendor, active DRM kernel driver, Vulkan ICDs, and 32-bit Proton readiness."""
    hw = collect_static_hardware()
    gpu_name = hw.gpu_summary
    vendor = hw.gpu_vendor

    active_driver = "desconhecido"
    try:
        for ue in sorted(Path("/sys/class/drm").glob("card[0-9]*/device/uevent")):
            txt = ue.read_text(encoding="utf-8", errors="ignore")
            for ln in txt.splitlines():
                if ln.startswith("DRIVER="):
                    drv = ln.split("=", 1)[1].strip()
                    if drv:
                        active_driver = drv
                        break
            if active_driver != "desconhecido":
                break
    except Exception:
        pass

    icd_dir = Path("/usr/share/vulkan/icd.d")
    vulkan_ready = icd_dir.exists() and any(icd_dir.glob("*.json"))

    multilib_vulkan = False
    dq = shutil.which("dpkg-query")
    if dq:
        try:
            chk_pkgs = ["mesa-vulkan-drivers:i386", "libvulkan1:i386", "nvidia-driver-550", "nvidia-driver-570", "nvidia-driver-575"]
            p = subprocess.run([dq, "-W", "-f=${Package}\t${Status}\n", *chk_pkgs], capture_output=True, text=True, timeout=3, check=False)
            for ln in p.stdout.splitlines():
                if "install ok installed" in ln and ":i386" in ln:
                    multilib_vulkan = True
        except Exception:
            pass

    rec_pkg = "mesa-vulkan-drivers"
    if vendor == "NVIDIA":
        rec_pkg = "nvidia-driver (via ubuntu-drivers)"
        ud = shutil.which("ubuntu-drivers")
        if ud:
            try:
                p = subprocess.run([ud, "list"], capture_output=True, text=True, timeout=4, check=False)
                lines = [l.strip() for l in p.stdout.splitlines() if "nvidia-driver" in l]
                if lines:
                    rec_pkg = lines[-1]
            except Exception:
                pass

    if vendor == "NVIDIA" and active_driver != "nvidia":
        summary = f"Driver livre '{active_driver}' ativo • Instale o driver proprietário NVIDIA para jogos DX12/Proton"
    elif vendor == "NVIDIA":
        summary = f"Driver proprietário NVIDIA ativo ({active_driver}) • Vulkan {'OK' if vulkan_ready else 'Verificando'}"
    else:
        summary = f"Driver kernel '{active_driver}' ativo • Mesa Vulkan Plug-and-Play pronto"

    return GpuDriverStatus(
        vendor=vendor,
        gpu_name=gpu_name,
        active_driver=active_driver,
        vulkan_ready=vulkan_ready,
        multilib_vulkan=multilib_vulkan,
        recommended_pkg=rec_pkg,
        summary=summary,
    )


def install_gpu_driver_async(mode: str, on_done: Callable[[bool, str], None]) -> None:
    """Install/repair NVIDIA or Mesa 32/64-bit Vulkan drivers, or test Vulkan in background."""

    def worker() -> None:
        if mode == "test_vulkan":
            vi = shutil.which("vulkaninfo")
            if vi:
                try:
                    p = subprocess.run([vi, "--summary"], capture_output=True, text=True, timeout=8, check=False)
                    if p.returncode == 0:
                        dev = next((l.strip() for l in p.stdout.splitlines() if "deviceName" in l), "Vulkan ativo")
                        GLib.idle_add(on_done, True, f"Vulkan OK: {dev}")
                        return
                except Exception:
                    pass
            icds = list(Path("/usr/share/vulkan/icd.d").glob("*.json")) if Path("/usr/share/vulkan/icd.d").exists() else []
            if icds:
                GLib.idle_add(on_done, True, f"Vulkan ICD detectado ({len(icds)} perfis ativos).")
            else:
                GLib.idle_add(on_done, False, "Nenhum ICD Vulkan encontrado.")
            return

        pk = shutil.which("pkexec")
        if not pk:
            GLib.idle_add(on_done, False, "pkexec indisponível neste sistema.")
            return

        if mode == "nvidia":
            ud = shutil.which("ubuntu-drivers")
            if not ud:
                GLib.idle_add(on_done, False, "ubuntu-drivers não instalado.")
                return
            cmd = [pk, "env", "DEBIAN_FRONTEND=noninteractive", ud, "install"]
            ok_msg = "Driver proprietário NVIDIA instalado! Reinicie para ativar."
        else:
            ag = shutil.which("apt-get")
            if not ag:
                GLib.idle_add(on_done, False, "apt-get indisponível.")
                return
            cmd = [
                pk,
                "env",
                "DEBIAN_FRONTEND=noninteractive",
                ag,
                "install",
                "-y",
                "mesa-vulkan-drivers",
                "mesa-vulkan-drivers:i386",
                "vulkan-tools",
                "libvulkan1",
                "libvulkan1:i386",
            ]
            ok_msg = "Drivers Mesa Vulkan 64-bit e 32-bit (Proton) verificados e atualizados!"

        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900, check=False)
            if proc.returncode == 0:
                GLib.idle_add(on_done, True, ok_msg)
            else:
                err = proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "Instalação de driver cancelada ou falhou."
                GLib.idle_add(on_done, False, err)
        except Exception as exc:
            GLib.idle_add(on_done, False, str(exc))

    threading.Thread(target=worker, daemon=True).start()


def terminate_user_process(pid: int) -> tuple[bool, str]:
    try:
        os.kill(pid, signal.SIGTERM)
        return True, f"Sinal SIGTERM enviado para PID {pid}."
    except PermissionError:
        return False, f"Sem permissão para encerrar processo do sistema (PID {pid})."
    except Exception as exc:
        return False, str(exc)


def run_flatpak_update_async(callback: Callable[[bool, str], None]) -> None:
    def worker() -> None:
        fp = shutil.which("flatpak")
        if not fp:
            GLib.idle_add(callback, False, "Flatpak indisponível.")
            return
        try:
            proc = subprocess.run([fp, "update", "-y", "--noninteractive"], capture_output=True, text=True, timeout=600, check=False)
            if proc.returncode == 0:
                GLib.idle_add(callback, True, "Todos os apps Flatpak atualizados!")
            else:
                GLib.idle_add(callback, False, proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "Erro na atualização.")
        except Exception as exc:
            GLib.idle_add(callback, False, str(exc))

    threading.Thread(target=worker, daemon=True).start()


def detect_gpu_driver_status() -> GpuDriverStatus:
    """Inspect real GPU vendor, active DRM kernel driver, Vulkan ICDs, and 32-bit Proton readiness."""
    hw = collect_static_hardware()
    gpu_name = hw.gpu_summary
    vendor = hw.gpu_vendor

    active_driver = "desconhecido"
    try:
        for ue in sorted(Path("/sys/class/drm").glob("card[0-9]*/device/uevent")):
            txt = ue.read_text(encoding="utf-8", errors="ignore")
            for ln in txt.splitlines():
                if ln.startswith("DRIVER="):
                    drv = ln.split("=", 1)[1].strip()
                    if drv:
                        active_driver = drv
                        break
            if active_driver != "desconhecido":
                break
    except Exception:
        pass

    icd_dir = Path("/usr/share/vulkan/icd.d")
    vulkan_ready = icd_dir.exists() and any(icd_dir.glob("*.json"))

    multilib_vulkan = False
    dq = shutil.which("dpkg-query")
    if dq:
        try:
            chk_pkgs = ["mesa-vulkan-drivers:i386", "libvulkan1:i386", "nvidia-driver-550", "nvidia-driver-570", "nvidia-driver-575"]
            p = subprocess.run([dq, "-W", "-f=${Package}\t${Status}\n", *chk_pkgs], capture_output=True, text=True, timeout=3, check=False)
            for ln in p.stdout.splitlines():
                if "install ok installed" in ln and ":i386" in ln:
                    multilib_vulkan = True
        except Exception:
            pass

    rec_pkg = "mesa-vulkan-drivers"
    if vendor == "NVIDIA":
        rec_pkg = "nvidia-driver (via ubuntu-drivers)"
        ud = shutil.which("ubuntu-drivers")
        if ud:
            try:
                p = subprocess.run([ud, "list"], capture_output=True, text=True, timeout=4, check=False)
                lines = [l.strip() for l in p.stdout.splitlines() if "nvidia-driver" in l]
                if lines:
                    rec_pkg = lines[-1]
            except Exception:
                pass

    if vendor == "NVIDIA" and active_driver != "nvidia":
        summary = f"Driver livre '{active_driver}' ativo • Instale o driver proprietário NVIDIA para jogos DX12/Proton"
    elif vendor == "NVIDIA":
        summary = f"Driver proprietário NVIDIA ativo ({active_driver}) • Vulkan {'OK' if vulkan_ready else 'Verificando'}"
    else:
        summary = f"Driver kernel '{active_driver}' ativo • Mesa Vulkan Plug-and-Play pronto"

    return GpuDriverStatus(
        vendor=vendor,
        gpu_name=gpu_name,
        active_driver=active_driver,
        vulkan_ready=vulkan_ready,
        multilib_vulkan=multilib_vulkan,
        recommended_pkg=rec_pkg,
        summary=summary,
    )


def install_gpu_driver_async(mode: str, on_done: Callable[[bool, str], None]) -> None:
    """Install/repair NVIDIA or Mesa 32/64-bit Vulkan drivers, or test Vulkan in background."""

    def worker() -> None:
        if mode == "test_vulkan":
            vi = shutil.which("vulkaninfo")
            if vi:
                try:
                    p = subprocess.run([vi, "--summary"], capture_output=True, text=True, timeout=8, check=False)
                    if p.returncode == 0:
                        dev = next((l.strip() for l in p.stdout.splitlines() if "deviceName" in l), "Vulkan ativo")
                        GLib.idle_add(on_done, True, f"Vulkan OK: {dev}")
                        return
                except Exception:
                    pass
            icds = list(Path("/usr/share/vulkan/icd.d").glob("*.json")) if Path("/usr/share/vulkan/icd.d").exists() else []
            if icds:
                GLib.idle_add(on_done, True, f"Vulkan ICD detectado ({len(icds)} perfis ativos).")
            else:
                GLib.idle_add(on_done, False, "Nenhum ICD Vulkan encontrado.")
            return

        pk = shutil.which("pkexec")
        if not pk:
            GLib.idle_add(on_done, False, "pkexec indisponível neste sistema.")
            return

        if mode == "nvidia":
            ud = shutil.which("ubuntu-drivers")
            if not ud:
                GLib.idle_add(on_done, False, "ubuntu-drivers não instalado.")
                return
            cmd = [pk, "env", "DEBIAN_FRONTEND=noninteractive", ud, "install"]
            ok_msg = "Driver proprietário NVIDIA instalado! Reinicie para ativar."
        else:
            ag = shutil.which("apt-get")
            if not ag:
                GLib.idle_add(on_done, False, "apt-get indisponível.")
                return
            cmd = [
                pk,
                "env",
                "DEBIAN_FRONTEND=noninteractive",
                ag,
                "install",
                "-y",
                "mesa-vulkan-drivers",
                "mesa-vulkan-drivers:i386",
                "vulkan-tools",
                "libvulkan1",
                "libvulkan1:i386",
            ]
            ok_msg = "Drivers Mesa Vulkan 64-bit e 32-bit (Proton) verificados e atualizados!"

        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900, check=False)
            if proc.returncode == 0:
                GLib.idle_add(on_done, True, ok_msg)
            else:
                err = proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "Instalação de driver cancelada ou falhou."
                GLib.idle_add(on_done, False, err)
        except Exception as exc:
            GLib.idle_add(on_done, False, str(exc))

    threading.Thread(target=worker, daemon=True).start()
