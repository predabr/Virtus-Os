"""APT & local .deb package backend for Virtus Store (42 curated apps + live icons)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from gi.repository import GLib


@dataclass(frozen=True)
class AptUpdateInfo:
    pkg_name: str
    new_version: str
    old_version: str
    category: str
    is_security: bool


def _classify_apt_update(pkg_name: str, suite: str) -> tuple[str, bool]:
    is_security = "security" in suite.lower()
    low = pkg_name.lower()
    if low.startswith(("linux-image", "linux-headers", "linux-generic", "linux-firmware")):
        return "Kernel & Firmware", is_security
    if any(k in low for k in ("mesa", "vulkan", "nvidia", "amdgpu", "drm", "pipewire", "wireplumber")):
        return "Drivers & Mídia", is_security
    if low.startswith(("brave", "firefox", "chromium", "luxmc")):
        return "Apps & Navegador", is_security
    if is_security:
        return "Segurança", True
    return "Sistema (.deb)", False


@dataclass(frozen=True)
class DebPackageInfo:
    pkg_name: str
    name: str
    summary: str
    version: str
    section: str
    installed: bool
    publisher: str = "Ubuntu Oficial"
    icon_name: str = ""
    flathub_id: str = ""
    accent_color: str = "#3B82F6"
    launch_bin: str = ""
    local_path: str | None = None
    description: str = ""


DEB_CATEGORIES: tuple[str, ...] = (
    "Todos",
    "Jogos",
    "Performance",
    "Mídia & Arte",
    "Desenvolvimento",
    "Internet",
    "Sistema",
    "Periféricos",
)

# 42 Curated native .deb packages:
# (pkg_name, display_name, publisher, summary, section, icon_name, flathub_id, accent_color, launch_bin)
CURATED_DEB_SPECS: tuple[tuple[str, str, str, str, str, str, str, str, str], ...] = (
    # --- Jogos ---
    ("luxmc", "Luxmc", "Luxmc / Virtus", "Launcher Linux-first ultrarrápido para Minecraft com mods e perfis.", "Jogos", "luxmc", "", "#2563EB", "luxmc"),
    ("steam-installer", "Steam", "Valve Corporation", "Plataforma líder de PC Gaming com Steam Play e Proton integrados.", "Jogos", "", "com.valvesoftware.Steam", "#1D4ED8", "steam"),
    ("lutris", "Lutris", "Lutris", "Central universal para Battle.net, EA App, Ubisoft e clássicos.", "Jogos", "", "net.lutris.Lutris", "#D97706", "lutris"),
    ("retroarch", "RetroArch", "Libretro", "Emulador tudo-em-um com shaders CRT, baixa latência e conquistas.", "Jogos", "", "org.libretro.RetroArch", "#7C3AED", "retroarch"),
    ("dolphin-emu", "Dolphin Emulator", "Dolphin Team", "Emulador de GameCube e Wii em HD/4K com Vulkan.", "Jogos", "", "org.DolphinEmu.dolphin-emu", "#0284C7", "dolphin-emu"),
    ("supertuxkart", "SuperTuxKart", "SuperTuxKart Team", "Corrida arcade 3D divertida com suporte a controles e multiplayer.", "Jogos", "", "net.supertuxkart.SuperTuxKart", "#E11D48", "supertuxkart"),
    ("0ad", "0 A.D.", "Wildfire Games", "Estratégia em tempo real histórica em 3D gratuito.", "Jogos", "", "com.play0ad.zeroad", "#B45309", "0ad"),
    ("minetest", "Luanti (Minetest)", "Minetest Team", "Engine sandbox voxel open-source ultraleve com milhares de mods.", "Jogos", "", "net.minetest.Minetest", "#16A34A", "minetest"),
    ("dosbox", "DOSBox", "DOSBox Team", "Emulador clássico para rodar jogos retrô de MS-DOS.", "Jogos", "dosbox", "", "#EA580C", "dosbox"),
    ("scummvm", "ScummVM", "ScummVM Team", "Rode clássicos adventure point-and-click de PC com som e gráficos fiéis.", "Jogos", "", "org.scummvm.ScummVM", "#15803D", "scummvm"),

    # --- Performance ---
    ("gamemode", "Feral GameMode", "Feral Interactive", "Otimização automática de CPU governor, prioridade e I/O em jogos.", "Performance", "gamemode", "", "#EF4444", ""),
    ("mangohud", "MangoHud", "FlightlessMango", "Overlay leve de FPS, frametime, uso de GPU/CPU e temperaturas.", "Performance", "mangohud", "", "#10B981", ""),
    ("gamescope", "Gamescope", "Valve Corporation", "Micro-compositor gamer com upscaling AMD FSR, HDR e trava de resolução.", "Performance", "gamescope", "", "#6366F1", ""),
    ("wine", "Wine", "WineHQ", "Camada de compatibilidade nativa para rodar jogos e apps Windows.", "Performance", "wine", "", "#BE123C", ""),
    ("winetricks", "Winetricks", "WineHQ", "Instale DLLs, fontes e runtimes DirectX facilmente em prefixos Wine.", "Performance", "winetricks", "", "#9F1239", "winetricks"),
    ("vulkan-tools", "Vulkan Tools", "Khronos Group", "Ferramentas de diagnóstico `vulkaninfo` e `vkcube` para sua GPU.", "Performance", "vulkan-tools", "", "#DC2626", "vkcube"),
    ("cpu-x", "CPU-X", "X0rg", "Informações completas de CPU, placa-mãe, RAM e caches (estilo CPU-Z).", "Performance", "", "io.github.thetumultuousunicornofdarkness.cpu-x", "#0891B2", "cpu-x"),

    # --- Mídia & Arte ---
    ("obs-studio", "OBS Studio", "OBS Project", "Gravação e streaming em 60fps com aceleração de hardware NVENC/VAAPI.", "Mídia & Arte", "", "com.obsproject.Studio", "#334155", "obs"),
    ("vlc", "VLC Media Player", "VideoLAN", "Reprodutor universal de vídeos, clipes de gameplay e áudio.", "Mídia & Arte", "", "org.videolan.VLC", "#EA580C", "vlc"),
    ("mpv", "mpv Player", "mpv", "Reprodutor minimalista e ultrarrápido com aceleração de GPU.", "Mídia & Arte", "", "io.mpv.Mpv", "#7C3AED", "mpv"),
    ("gimp", "GIMP", "GIMP Team", "Editor de imagens avançado para thumbnails, artes e texturas.", "Mídia & Arte", "", "org.gimp.GIMP", "#6B7280", "gimp"),
    ("krita", "Krita", "KDE / Krita", "Pintura digital profissional, ilustração e conceito de arte.", "Mídia & Arte", "", "org.kde.krita", "#EC4899", "krita"),
    ("inkscape", "Inkscape", "Inkscape", "Editor vetorial SVG profissional para logos e interfaces.", "Mídia & Arte", "", "org.inkscape.Inkscape", "#475569", "inkscape"),
    ("blender", "Blender", "Blender Foundation", "Suíte completa de modelagem 3D, animação e renderização.", "Mídia & Arte", "", "org.blender.Blender", "#F97316", "blender"),
    ("kdenlive", "Kdenlive", "KDE", "Editor de vídeo não-linear rápido para editar suas gameplays.", "Mídia & Arte", "", "org.kde.kdenlive", "#0284C7", "kdenlive"),
    ("audacity", "Audacity", "Muse Group", "Gravador e editor de áudio multipista para podcasts e voz.", "Mídia & Arte", "", "org.audacityteam.Audacity", "#2563EB", "audacity"),
    ("handbrake", "HandBrake", "HandBrake Team", "Conversor e compressor rápido de vídeos e clipes MP4/MKV.", "Mídia & Arte", "", "fr.handbrake.ghb", "#0D9488", "ghb"),

    # --- Desenvolvimento ---
    ("git", "Git", "Git SCM", "Controle de versão distribuído padrão para seus projetos.", "Desenvolvimento", "git", "", "#F05032", ""),
    ("neovim", "Neovim", "Neovim", "Editor de código hiper-extensível ultrarrápido no terminal.", "Desenvolvimento", "neovim", "", "#16A34A", "nvim"),
    ("tmux", "tmux", "tmux", "Multiplexador de terminal para dividir sessões e rodar processos.", "Desenvolvimento", "tmux", "", "#059669", "tmux"),
    ("meld", "Meld", "GNOME", "Comparador visual de arquivos, pastas e conflitos Git.", "Desenvolvimento", "", "org.gnome.meld", "#4F46E5", "meld"),
    ("docker.io", "Docker Engine", "Docker", "Contêineres isolados para servidores locais, bancos e builds.", "Desenvolvimento", "docker", "", "#0284C7", ""),

    # --- Internet ---
    ("qbittorrent", "qBittorrent", "qBittorrent", "Cliente torrent leve, rápido e sem anúncios.", "Internet", "", "org.qbittorrent.qBittorrent", "#2563EB", "qbittorrent"),
    ("transmission-gtk", "Transmission", "Transmission", "Cliente BitTorrent minimalista integrado ao desktop.", "Internet", "", "com.transmissionbt.Transmission", "#DC2626", "transmission-gtk"),
    ("filezilla", "FileZilla", "FileZilla", "Cliente FTP, FTPS e SFTP rápido para gerenciar servidores.", "Internet", "", "org.filezillaproject.Filezilla", "#B91C1C", "filezilla"),
    ("remmina", "Remmina", "Remmina", "Acesso remoto RDP, VNC e SSH com baixa latência.", "Internet", "", "org.remmina.Remmina", "#10B981", "remmina"),
    ("thunderbird", "Thunderbird", "Mozilla", "Cliente de e-mail, calendário e feeds open-source.", "Internet", "", "org.mozilla.Thunderbird", "#0EA5E9", "thunderbird"),

    # --- Sistema ---
    ("btop", "btop++", "aristocratos", "Monitor de CPU, GPU, memória, discos e rede com gráficos no terminal.", "Sistema", "btop", "", "#0EA5E9", "btop"),
    ("fastfetch", "Fastfetch", "fastfetch-cli", "Resumo ultrarrápido de hardware e sistema para terminal.", "Sistema", "fastfetch", "", "#6366F1", ""),
    ("gparted", "GParted", "GNOME / GParted", "Gerenciador gráfico seguro para partições, SSDs e pendrives.", "Sistema", "gparted", "", "#334155", "gparted"),
    ("timeshift", "Timeshift", "Linux Mint", "Pontos de restauração e snapshots do sistema antes de alterações.", "Sistema", "timeshift", "", "#DC2626", "timeshift-gtk"),
    ("flameshot", "Flameshot", "Flameshot", "Captura de tela rápida com setas, texto e recorte instantâneo.", "Sistema", "", "org.flameshot.Flameshot", "#8B5CF6", "flameshot"),
    ("bleachbit", "BleachBit", "BleachBit", "Limpeza profunda de caches, registros e espaço em disco.", "Sistema", "", "org.bleachbit.BleachBit", "#0369A1", "bleachbit"),

    # --- Periféricos ---
    ("piper", "Piper", "Libratbag", "Configure DPI, polling rate, RGB e botões de mouses gamer.", "Periféricos", "piper", "", "#EC4899", "piper"),
    ("solaar", "Solaar", "Linux-Logitech", "Gerenciador de receptores Lightspeed/Unifying e periféricos Logitech.", "Periféricos", "solaar", "", "#06B6D4", "solaar"),
    ("openrgb", "OpenRGB", "OpenRGB", "Controle unificado de iluminação RGB para placas, RAM e periféricos.", "Periféricos", "", "org.openrgb.OpenRGB", "#10B981", "openrgb"),
)

FLATPAK_TO_DEB_MAP: dict[str, str] = {
    flathub_id: pkg
    for pkg, _t, _p, _s, _sec, _in, flathub_id, _ac, _lb in CURATED_DEB_SPECS
    if flathub_id
}

CURATED_DEB_MAP: dict[str, tuple[str, str, str, str, str, str, str, str]] = {
    pkg: (title, pub, summary, section, iname, fid, accent, lbin)
    for pkg, title, pub, summary, section, iname, fid, accent, lbin in CURATED_DEB_SPECS
}


APT_NOISE_PREFIXES: tuple[str, ...] = (
    "lib",
    "python3-",
    "python-",
    "perl",
    "ruby",
    "php",
    "golang-",
    "node-",
    "r-cran-",
    "gir1.2-",
    "fonts-",
    "xserver-",
    "linux-",
    "apache2",
    "ubuntu-",
    "lvm2",
    "rsyslog",
    "devscripts",
    "backuppc",
    "rabbitmq",
    "jfsutils",
    "printer-driver",
    "angband",
    "rygel",
)

APT_NOISE_SUFFIXES: tuple[str, ...] = (
    "-dev",
    "-dbg",
    "-dbgsym",
    "-doc",
    "-docs",
    "-common",
    "-data",
    "-bin",
    "-daemon",
    "-dbusd",
    "-plugins",
    "-plugin",
    "-utils",
    "-client",
    "-server",
    "-headers",
    "-modules",
    "-l10n",
    "-i18n",
    "-pristine",
    "-custom",
)


def _is_apt_noise(pkg: str) -> bool:
    low = pkg.lower()
    if low in CURATED_DEB_MAP:
        return False
    if low.startswith(APT_NOISE_PREFIXES) or low.endswith(APT_NOISE_SUFFIXES):
        return True
    return False


class DebBackend:
    """Async wrapper around dpkg-query, dpkg-deb, apt-cache, and pkexec apt-get."""

    def __init__(self) -> None:
        self.dpkg_query = shutil.which("dpkg-query")
        self.dpkg_deb = shutil.which("dpkg-deb")
        self.apt_cache = shutil.which("apt-cache")
        self.apt_get = shutil.which("apt-get")
        self.apt = shutil.which("apt")
        self.pkexec = shutil.which("pkexec")

    @property
    def available(self) -> bool:
        return self.dpkg_query is not None and self.apt_cache is not None

    def get_curated_fallback(self) -> list[DebPackageInfo]:
        return [
            DebPackageInfo(
                pkg_name=pkg,
                name=title,
                summary=summary,
                version="APT",
                section=section,
                installed=False,
                publisher=pub,
                icon_name=iname,
                flathub_id=fid,
                accent_color=accent,
                launch_bin=lbin,
                description=summary,
            )
            for pkg, title, pub, summary, section, iname, fid, accent, lbin in CURATED_DEB_SPECS
        ]

    def _installed_versions_batch(self, pkg_names: list[str]) -> dict[str, str]:
        if not self.dpkg_query or not pkg_names:
            return {}
        try:
            proc = subprocess.run(
                [self.dpkg_query, "-W", "-f=${Package}\t${Status}\t${Version}\n", *pkg_names],
                capture_output=True,
                text=True,
                timeout=6,
                check=False,
            )
            installed: dict[str, str] = {}
            for line in proc.stdout.splitlines():
                parts = line.split("\t")
                if len(parts) >= 3 and "install ok installed" in parts[1]:
                    installed[parts[0].strip()] = parts[2].strip()
            return installed
        except Exception:
            return {}

    def is_installed_sync(self, pkg_name: str) -> tuple[bool, str]:
        versions = self._installed_versions_batch([pkg_name])
        if pkg_name in versions:
            return True, versions[pkg_name]
        return False, ""

    def get_package_info_sync(self, pkg_name: str) -> DebPackageInfo | None:
        installed, inst_ver = self.is_installed_sync(pkg_name)
        meta = CURATED_DEB_MAP.get(pkg_name)
        title = meta[0] if meta else pkg_name
        publisher = meta[1] if meta else "Ubuntu Oficial"
        summary = meta[2] if meta else f"Pacote nativo {pkg_name} (APT)"
        section = meta[3] if meta else "APT"
        iname = meta[4] if meta else ""
        fid = meta[5] if meta else ""
        accent = meta[6] if meta else "#3B82F6"
        lbin = meta[7] if meta else ""
        description = summary
        version = inst_ver

        if self.apt_cache:
            try:
                proc = subprocess.run(
                    [self.apt_cache, "show", pkg_name],
                    capture_output=True,
                    text=True,
                    timeout=6,
                    check=False,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    for line in proc.stdout.splitlines():
                        if line.startswith("Version:") and not version:
                            version = line.split(":", 1)[1].strip()
                        elif line.startswith("Section:") and section == "APT":
                            section = line.split(":", 1)[1].strip()
                        elif (
                            line.startswith("Description:")
                            or line.startswith("Description-en:")
                            or line.startswith("Description-pt")
                        ):
                            desc_first = line.split(":", 1)[1].strip()
                            if desc_first and not meta:
                                summary = desc_first
                                description = desc_first
            except Exception:
                pass

        return DebPackageInfo(
            pkg_name=pkg_name,
            name=title,
            summary=summary,
            version=version or "APT",
            section=section,
            installed=installed,
            publisher=publisher,
            icon_name=iname,
            flathub_id=fid,
            accent_color=accent,
            launch_bin=lbin,
            description=description,
        )

    def list_curated_async(
        self,
        callback: Callable[[list[DebPackageInfo], str | None], None],
    ) -> None:
        def worker() -> None:
            pkg_names = [p[0] for p in CURATED_DEB_SPECS]
            installed = self._installed_versions_batch(pkg_names)
            items = [
                DebPackageInfo(
                    pkg_name=pkg,
                    name=title,
                    summary=summary,
                    version=installed.get(pkg, "APT"),
                    section=section,
                    installed=pkg in installed,
                    publisher=pub,
                    icon_name=iname,
                    flathub_id=fid,
                    accent_color=accent,
                    launch_bin=lbin,
                    description=summary,
                )
                for pkg, title, pub, summary, section, iname, fid, accent, lbin in CURATED_DEB_SPECS
            ]
            GLib.idle_add(callback, items, None)

        threading.Thread(target=worker, daemon=True).start()

    def search_apt_sync(self, query: str, limit: int = 6) -> list[DebPackageInfo]:
        clean_q = query.strip()
        if len(clean_q) < 2 or not self.apt_cache:
            return []

        low_q = clean_q.lower()
        curated_hits: list[DebPackageInfo] = []
        seen: set[str] = set()
        for pkg, (title, pub, summary, section, iname, fid, accent, lbin) in CURATED_DEB_MAP.items():
            if low_q in pkg.lower() or low_q in title.lower():
                seen.add(pkg)
                curated_hits.append(
                    DebPackageInfo(
                        pkg_name=pkg,
                        name=title,
                        summary=summary,
                        version="APT",
                        section=section,
                        installed=False,
                        publisher=pub,
                        icon_name=iname,
                        flathub_id=fid,
                        accent_color=accent,
                        launch_bin=lbin,
                        description=summary,
                    )
                )

        raw_matches: list[tuple[str, str]] = []
        try:
            proc = subprocess.run(
                [self.apt_cache, "search", "--names-only", clean_q],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    if " - " not in line:
                        continue
                    pkg, desc = line.split(" - ", 1)
                    pkg = pkg.strip()
                    if not pkg or pkg in seen or _is_apt_noise(pkg):
                        continue
                    seen.add(pkg)
                    raw_matches.append((pkg, desc.strip()))
                    if len(raw_matches) >= limit:
                        break
        except Exception:
            pass

        all_names = [d.pkg_name for d in curated_hits] + [p for p, _ in raw_matches]
        installed = self._installed_versions_batch(all_names)

        results: list[DebPackageInfo] = []
        for d in curated_hits:
            results.append(
                DebPackageInfo(
                    pkg_name=d.pkg_name,
                    name=d.name,
                    summary=d.summary,
                    version=installed.get(d.pkg_name, "APT"),
                    section=d.section,
                    installed=d.pkg_name in installed,
                    publisher=d.publisher,
                    icon_name=d.icon_name,
                    flathub_id=d.flathub_id,
                    accent_color=d.accent_color,
                    launch_bin=d.launch_bin,
                    description=d.description,
                )
            )
        for pkg, desc in raw_matches:
            results.append(
                DebPackageInfo(
                    pkg_name=pkg,
                    name=pkg,
                    summary=desc,
                    version=installed.get(pkg, "APT"),
                    section="Sistema",
                    installed=pkg in installed,
                    publisher="Ubuntu Oficial",
                    icon_name=pkg,
                    flathub_id="",
                    accent_color="#4F46E5",
                    launch_bin=pkg,
                    description=desc,
                )
            )
        return results

    def search_apt_async(
        self,
        query: str,
        callback: Callable[[list[DebPackageInfo], str | None], None],
        limit: int = 6,
    ) -> None:
        clean_q = query.strip()
        if len(clean_q) < 2:
            GLib.idle_add(callback, [], None)
            return

        def worker() -> None:
            if not self.apt_cache:
                GLib.idle_add(callback, [], "apt-cache indisponível.")
                return
            try:
                results = self.search_apt_sync(clean_q, limit=limit)
                GLib.idle_add(callback, results, None)
            except Exception as exc:
                GLib.idle_add(callback, [], str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def inspect_local_deb(self, path: Path) -> DebPackageInfo | None:
        if not self.dpkg_deb or not path.exists():
            return None
        try:
            proc = subprocess.run(
                [self.dpkg_deb, "-f", str(path)],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            if proc.returncode != 0:
                return None

            pkg_name = path.stem
            version = ""
            section = "Pacote Local"
            desc_lines: list[str] = []
            in_desc = False
            for line in proc.stdout.splitlines():
                if line.startswith("Package:"):
                    pkg_name = line.split(":", 1)[1].strip()
                    in_desc = False
                elif line.startswith("Version:"):
                    version = line.split(":", 1)[1].strip()
                    in_desc = False
                elif line.startswith("Section:"):
                    section = line.split(":", 1)[1].strip()
                    in_desc = False
                elif line.startswith("Description:"):
                    desc_lines.append(line.split(":", 1)[1].strip())
                    in_desc = True
                elif in_desc and line.startswith(" "):
                    desc_lines.append(line.strip())
                else:
                    in_desc = False

            summary = desc_lines[0] if desc_lines else f"Arquivo local {path.name}"
            full_desc = "\n".join(desc_lines) if desc_lines else summary
            installed, _ = self.is_installed_sync(pkg_name)
            meta = CURATED_DEB_MAP.get(pkg_name)
            return DebPackageInfo(
                pkg_name=pkg_name,
                name=meta[0] if meta else pkg_name,
                summary=summary,
                version=version or "local",
                section=section,
                installed=installed,
                publisher=meta[1] if meta else "Pacote Local",
                icon_name=meta[4] if meta else "",
                flathub_id=meta[5] if meta else "",
                accent_color=meta[6] if meta else "#7C5CFF",
                launch_bin=meta[7] if meta else "",
                local_path=str(path.resolve()),
                description=full_desc,
            )
        except Exception:
            return None

    def launch_deb(self, pkg: DebPackageInfo) -> tuple[bool, str]:
        cmd = pkg.launch_bin or pkg.pkg_name
        if not shutil.which(cmd):
            return False, f"Executável '{cmd}' não encontrado."
        try:
            subprocess.Popen(
                [cmd],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True, f"Abrindo {pkg.name}..."
        except Exception as exc:
            return False, str(exc)

    def install_async(self, pkg_or_path: str, on_done: Callable[[bool, str], None]) -> None:
        def worker() -> None:
            if not self.pkexec or not self.apt_get:
                GLib.idle_add(on_done, False, "pkexec/apt-get indisponível neste sistema.")
                return
            try:
                proc = subprocess.run(
                    [self.pkexec, self.apt_get, "install", "-y", pkg_or_path],
                    capture_output=True,
                    text=True,
                    timeout=900,
                    check=False,
                )
                if proc.returncode == 0:
                    GLib.idle_add(on_done, True, f"Pacote instalado: {Path(pkg_or_path).name}")
                else:
                    err = proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "Instalação cancelada ou falhou."
                    GLib.idle_add(on_done, False, err)
            except Exception as exc:
                GLib.idle_add(on_done, False, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def remove_async(self, pkg_name: str, on_done: Callable[[bool, str], None]) -> None:
        def worker() -> None:
            if not self.pkexec or not self.apt_get:
                GLib.idle_add(on_done, False, "pkexec/apt-get indisponível neste sistema.")
                return
            try:
                proc = subprocess.run(
                    [self.pkexec, self.apt_get, "remove", "-y", pkg_name],
                    capture_output=True,
                    text=True,
                    timeout=300,
                    check=False,
                )
                if proc.returncode == 0:
                    GLib.idle_add(on_done, True, f"Pacote {pkg_name} removido.")
                else:
                    err = proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "Remoção cancelada ou falhou."
                    GLib.idle_add(on_done, False, err)
            except Exception as exc:
                GLib.idle_add(on_done, False, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def list_apt_updates_sync(self) -> list[AptUpdateInfo]:
        if not self.apt:
            return []
        try:
            env = {**os.environ, "LC_ALL": "C"}
            proc = subprocess.run(
                [self.apt, "list", "--upgradable"],
                capture_output=True,
                text=True,
                env=env,
                timeout=15,
                check=False,
            )
            if proc.returncode != 0:
                return []

            updates: list[AptUpdateInfo] = []
            for raw_line in proc.stdout.splitlines():
                line = raw_line.strip()
                if not line or line.startswith("Listing") or "/" not in line:
                    continue
                pkg_name, rest = line.split("/", 1)
                parts = rest.split()
                if len(parts) < 2:
                    continue
                suite = parts[0]
                new_ver = parts[1]
                m = re.search(r"\[upgradable from:\s*([^\]]+)\]", rest)
                old_ver = m.group(1).strip() if m else "instalado"
                cat, is_sec = _classify_apt_update(pkg_name, suite)
                updates.append(
                    AptUpdateInfo(
                        pkg_name=pkg_name.strip(),
                        new_version=new_ver,
                        old_version=old_ver,
                        category=cat,
                        is_security=is_sec,
                    )
                )

            prio = {
                "Kernel & Firmware": 0,
                "Drivers & Mídia": 1,
                "Apps & Navegador": 2,
                "Segurança": 3,
                "Sistema (.deb)": 4,
            }
            updates.sort(key=lambda u: (prio.get(u.category, 9), u.pkg_name))
            return updates
        except Exception:
            return []

    def list_apt_updates_async(
        self,
        callback: Callable[[list[AptUpdateInfo], str | None], None],
    ) -> None:
        def worker() -> None:
            updates = self.list_apt_updates_sync()
            GLib.idle_add(callback, updates, None)

        threading.Thread(target=worker, daemon=True).start()

    def upgrade_system_async(self, on_done: Callable[[bool, str], None]) -> None:
        def worker() -> None:
            if not self.pkexec or not self.apt_get:
                GLib.idle_add(on_done, False, "pkexec/apt-get indisponível neste sistema.")
                return
            try:
                proc = subprocess.run(
                    [
                        self.pkexec,
                        "env",
                        "DEBIAN_FRONTEND=noninteractive",
                        "sh",
                        "-c",
                        "apt-get update && apt-get upgrade -y",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=900,
                    check=False,
                )
                if proc.returncode == 0:
                    GLib.idle_add(on_done, True, "Sistema, kernel e pacotes .deb atualizados!")
                else:
                    err = (
                        proc.stderr.strip().splitlines()[-1]
                        if proc.stderr.strip()
                        else "Atualização do sistema cancelada ou falhou."
                    )
                    GLib.idle_add(on_done, False, err)
            except Exception as exc:
                GLib.idle_add(on_done, False, str(exc))

        threading.Thread(target=worker, daemon=True).start()
