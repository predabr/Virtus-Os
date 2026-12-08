#!/usr/bin/env python3
"""Virtus Hub — NZXT CAM + Armoury Crate + Mission Center + Libadwaita Control Center."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent
PROJECT_APPS_DIR = APP_ROOT.parent
STORE_DIR = PROJECT_APPS_DIR / "virtus-store"
for p in (str(PROJECT_APPS_DIR), str(APP_ROOT), str(STORE_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from common.virtus_ui import (  # noqa: E402
    RadialGauge,
    SparklineChart,
    apply_accent_override,
    configure_dark_adwaita,
    create_app_monogram,
    create_radial_gauge_card,
    create_virtus_headerbar,
    load_brand_logo,
    load_virtus_css,
    resolve_asset_path,
    resolve_brand_icon_path,
)
from flathub_api import AppDetail, FlathubClient, ImageLoader  # noqa: E402
from system_info import (  # noqa: E402
    GARUDA_GAMER_KIT,
    GamerKitItem,
    LiveTelemetry,
    LiveTelemetrySampler,
    MangoHudSettings,
    StaticHardwareInfo,
    clear_safe_user_caches,
    collect_static_hardware,
    detect_displays,
    detect_gamepads,
    detect_gamer_kit_installed,
    detect_gpu_driver_status,
    detect_installed_launchers,
    detect_proton_ge_versions,
    get_audio_state,
    get_bluetooth_status,
    get_power_profile,
    get_user_cache_stats,
    install_gpu_driver_async,
    list_autostart_apps,
    list_top_processes,
    read_mangohud_settings,
    read_sysctl_gaming_status,
    run_flatpak_update_async,
    run_ping_test_async,
    set_autostart_enabled,
    set_power_profile,
    set_sink_volume,
    set_source_volume,
    terminate_user_process,
    toggle_sink_mute,
    toggle_source_mute,
    write_mangohud_settings,
)

PREFERENCES_PATH = Path.home() / ".config" / "virtus" / "preferences.json"

HUB_SECTIONS: tuple[tuple[str, str, str], ...] = (
    ("home", "Dashboard", "go-home-symbolic"),
    ("monitor", "Monitoramento", "utilities-system-monitor-symbolic"),
    ("tuning", "Turbo & Jogos", "preferences-system-symbolic"),
    ("gamer", "Kit Gamer", "input-gaming-symbolic"),
    ("appearance", "Aparência", "preferences-desktop-appearance-symbolic"),
    ("system", "Sistema & Áudio", "audio-volume-high-symbolic"),
)

# Armoury Crate inspired scenario profiles: (power_profile_id, title, subtitle, accent_hex)
SCENARIO_PROFILES: tuple[tuple[str, str, str, str], ...] = (
    ("power-saver", "Silencioso", "Menos ruído e consumo mínimo", "#00E5FF"),
    ("balanced", "Balanceado", "Uso diário fluido e responsivo", "#3B82F6"),
    ("performance", "Turbo Gamer", "FPS máximo e baixa latência", "#6E4BFF"),
)

ACCENT_SWATCHES: tuple[tuple[str, str], ...] = (
    ("#6E4BFF", "LordOS Violet"),
    ("#00E5FF", "Neon Cyan"),
    ("#2F8CFF", "Electric Blue"),
    ("#27C93F", "Gamer Green"),
    ("#FF5F56", "Crimson Red"),
    ("#FFBD2E", "Amber Gold"),
)

LAYOUT_PRESETS: tuple[tuple[str, str, str], ...] = (
    ("virtus", "Virtus (macOS / GNOME)", "Barra de status no topo + dock flutuante central"),
    ("minimal", "Gamer Foco Total", "Dock inteligente que oculta ao abrir jogos"),
    ("windows", "Estilo Windows 11", "Menu iniciar e aplicativos centralizados embaixo"),
    ("classic", "Clássico", "Barra inferior tradicional com lista completa"),
)

KIT_BRAND_COLORS: dict[str, str] = {
    "luxmc": "#2563EB",
    "com.valvesoftware.Steam": "#1E3A5F",
    "org.vinegarhq.Sober": "#10B981",
    "com.heroicgameslauncher.hgl": "#6366F1",
    "net.lutris.Lutris": "#D97706",
    "com.usebottles.bottles": "#E11D48",
    "org.libretro.RetroArch": "#0284C7",
    "net.pcsx2.PCSX2": "#2563EB",
    "org.DolphinEmu.dolphin-emu": "#0EA5E9",
    "net.rpcs3.RPCS3": "#7C3AED",
    "gamemode": "#F97316",
    "mangohud": "#EA580C",
    "gamescope": "#06B6D4",
    "net.davidotek.pupgui2": "#8B5CF6",
    "dev.vencord.Vesktop": "#5865F2",
    "com.obsproject.Studio": "#334155",
    "piper": "#14B8A6",
    "org.openrgb.OpenRGB": "#EC4899",
}


def _load_preferences() -> dict[str, object]:
    defaults: dict[str, object] = {
        "animation_factor": 0.75,
        "accent": "#6E4BFF",
        "layout_preset": "virtus",
        "traffic_side": "left",
        "dock_size": 54,
        "blur": True,
        "blur_strength": 10,
        "magiclamp": True,
        "scale": True,
        "overview": True,
        "wobbly": False,
        "allow_tearing": True,
        "vrr": True,
        "shader_cache": True,
        "night_light": False,
        "topbar_perf": True,
    }
    if PREFERENCES_PATH.exists():
        try:
            loaded = json.loads(PREFERENCES_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                defaults.update(loaded)
        except Exception:
            pass
    return defaults


def _save_preferences(prefs: dict[str, object]) -> None:
    PREFERENCES_PATH.parent.mkdir(parents=True, exist_ok=True)
    PREFERENCES_PATH.write_text(json.dumps(prefs, indent=2), encoding="utf-8")


class VirtusHubWindow(Adw.ApplicationWindow):
    """Streamlined 6-Tab Virtus Hub with Radial Gauges & Native Libadwaita Groups."""

    def __init__(self, app: Adw.Application, smoke_test: bool = False) -> None:
        super().__init__(application=app)
        self.set_title("Virtus Hub")
        self.set_default_size(1240, 790)
        self.set_size_request(940, 620)
        self.add_css_class("virtus-window")

        self.smoke_test = smoke_test
        self.prefs = _load_preferences()
        apply_accent_override(str(self.prefs.get("accent", "#6E4BFF")))

        self.static_hw: StaticHardwareInfo = collect_static_hardware()
        self.sampler = LiveTelemetrySampler()
        self.images = ImageLoader()
        self.api = FlathubClient()
        self._timer_id: int | None = None

        self.history: dict[str, list[float]] = {k: [] for k in ("cpu", "gpu", "ram", "disk", "net")}
        self.peaks: dict[str, float] = {"cpu": 0.0, "gpu": 0.0, "ram": 0.0}
        self.selected_resource = "cpu"
        self.last_telemetry: LiveTelemetry | None = None

        self.kit_installed: set[str] = set() if smoke_test else detect_gamer_kit_installed()
        self.kit_checks: dict[str, Gtk.CheckButton] = {}
        self._kit_installing = False
        self.kit_install_btn: Gtk.Button | None = None

        self.mh_settings: MangoHudSettings = read_mangohud_settings()
        self.mh_limit_btns: dict[int, Gtk.Button] = {}
        self.mh_pos_btns: dict[str, Gtk.Button] = {}
        self.mh_preview_lbl: Gtk.Label | None = None

        self.gs_res = "native"
        self.gs_upscale = "off"
        self.gs_hdr = False
        self.gs_gamemode = True
        self.gs_mangohud = True
        self.gs_res_btns: dict[str, Gtk.Button] = {}
        self.gs_up_btns: dict[str, Gtk.Button] = {}
        self.gs_cmd_lbl: Gtk.Label | None = None

        self.nav_list: Gtk.ListBox | None = None
        self.scenario_buttons: dict[str, Gtk.Button] = {}
        self.gauge_refs: dict[str, tuple[RadialGauge, Gtk.Label, Gtk.Label]] = {}

        self.mc_selector_btns: dict[str, Gtk.Button] = {}
        self.mc_selector_vals: dict[str, Gtk.Label] = {}
        self.mc_mini_charts: dict[str, SparklineChart] = {}
        self.mc_big_chart: SparklineChart | None = None
        self.mc_big_title: Gtk.Label | None = None
        self.mc_big_value: Gtk.Label | None = None
        self.mc_big_sub: Gtk.Label | None = None
        self.mc_detail_grid_labels: list[tuple[Gtk.Label, Gtk.Label]] = []

        self.swatch_buttons: dict[str, Gtk.Button] = {}
        self.side_buttons: dict[str, Gtk.Button] = {}
        self.layout_buttons: dict[str, Gtk.Button] = {}
        self.mini_preview_box: Gtk.Box | None = None

        self.ping_row: Adw.ActionRow | None = None
        self.cache_row: Adw.ActionRow | None = None
        self.proc_list_box: Gtk.Box | None = None
        self.proc_sort_by = "cpu"
        self.proc_sort_btns: dict[str, Gtk.Button] = {}
        self.gamepad_box: Gtk.Box | None = None

        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.toast_overlay.set_child(root_box)

        title_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title_lbl = Gtk.Label(label="Virtus Hub")
        title_lbl.add_css_class("virtus-sidebar-title")
        hw_pill = Gtk.Label(label=f"{self.static_hw.cpu_cores} Threads • {self.static_hw.ram_total_gb} GB")
        hw_pill.add_css_class("virtus-tag")
        title_box.append(title_lbl)
        title_box.append(hw_pill)

        store_btn = Gtk.Button(label="Virtus Store")
        store_btn.add_css_class("virtus-btn-primary")
        store_btn.connect("clicked", lambda *_: self._launch_store())

        header = create_virtus_headerbar(self, title_widget=title_box, end_widget=store_btn)
        root_box.append(header)

        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        split.set_vexpand(True)
        root_box.append(split)

        self.stack = Gtk.Stack()
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        self.stack.set_transition_type(Gtk.StackTransitionType.NONE)

        self._built_pages: set[str] = {"home"}
        self._page_hosts: dict[str, Gtk.Box] = {}
        self._page_builders = {
            "monitor": (self._build_monitor_page, False),
            "tuning": (self._build_tuning_page, True),
            "gamer": (self._build_gamer_page, True),
            "appearance": (self._build_appearance_page, True),
            "system": (self._build_system_page, True),
        }

        self.stack.add_named(self._wrap_clamped(self._build_home_page()), "home")
        for pid, (_builder, clamped) in self._page_builders.items():
            host = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            host.set_hexpand(True)
            host.set_vexpand(True)
            self._page_hosts[pid] = host
            self.stack.add_named(self._wrap_clamped(host) if clamped else self._wrap_scroll(host), pid)

        split.append(self._build_sidebar())
        split.append(self.stack)

        self._update_telemetry()

        if smoke_test:
            for sec_id, _, _ in HUB_SECTIONS:
                self._select_hub_section(sec_id)
            self._select_hub_section("home")
        else:
            self._timer_id = GLib.timeout_add(2000, self._on_telemetry_tick)
            self.connect("close-request", self._on_close)

    def _on_close(self, *_args: object) -> bool:
        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None
        return False

    def _wrap_scroll(self, child: Gtk.Widget) -> Gtk.ScrolledWindow:
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_hexpand(True)
        sw.set_vexpand(True)
        sw.set_child(child)
        return sw

    def _wrap_clamped(self, child: Gtk.Widget) -> Gtk.ScrolledWindow:
        clamp = Adw.Clamp()
        clamp.set_maximum_size(1020)
        clamp.set_tightening_threshold(700)
        clamp.set_child(child)
        return self._wrap_scroll(clamp)

    def _show_toast(self, text: str) -> None:
        toast = Adw.Toast.new(text)
        toast.set_timeout(3)
        self.toast_overlay.add_toast(toast)

    def _select_hub_section(self, sec_id: str) -> None:
        if sec_id not in self._built_pages and sec_id in self._page_builders:
            builder, _clamped = self._page_builders[sec_id]
            host = self._page_hosts[sec_id]
            host.append(builder())
            self._built_pages.add(sec_id)
            if sec_id == "monitor":
                self._update_telemetry()
        self.stack.set_visible_child_name(sec_id)

    def _jump_tab(self, tab_id: str) -> None:
        if self.nav_list is None:
            return
        for idx, (sec_id, _, _) in enumerate(HUB_SECTIONS):
            if sec_id == tab_id:
                row = self.nav_list.get_row_at_index(idx)
                if row is not None:
                    self.nav_list.select_row(row)
                return

    # ------------------------------------------------------------------ Sidebar
    def _build_sidebar(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.add_css_class("virtus-sidebar")
        box.set_size_request(214, -1)

        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        brand.set_margin_top(14)
        brand.set_margin_bottom(10)
        brand.set_margin_start(16)
        brand.set_margin_end(14)
        brand.set_valign(Gtk.Align.CENTER)
        brand.append(load_brand_logo("virtus-hub", 26))
        t = Gtk.Label(label="Virtus Hub")
        t.add_css_class("virtus-sidebar-title")
        t.set_xalign(0)
        brand.append(t)
        box.append(brand)

        self.nav_list = Gtk.ListBox()
        self.nav_list.add_css_class("navigation-sidebar")
        self.nav_list.add_css_class("virtus-nav")
        self.nav_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        first: Gtk.ListBoxRow | None = None
        for idx, (sec_id, title, icon_name) in enumerate(HUB_SECTIONS):
            row = Gtk.ListBoxRow()
            row.sec_id = sec_id  # type: ignore[attr-defined]
            rbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            icon = Gtk.Image.new_from_icon_name(icon_name)
            icon.set_pixel_size(16)
            rbox.append(icon)
            lbl = Gtk.Label(label=title, xalign=0)
            rbox.append(lbl)
            row.set_child(rbox)
            self.nav_list.append(row)
            if idx == 0:
                first = row
        if first is not None:
            self.nav_list.select_row(first)
        self.nav_list.connect(
            "row-selected",
            lambda _lb, r: self._select_hub_section(getattr(r, "sec_id")) if r else None,
        )
        box.append(self.nav_list)

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        box.append(spacer)

        ver = Gtk.Label(label=f"Kernel {self.static_hw.kernel_release.split('-')[0]} • {self.static_hw.session_type}", xalign=0)
        ver.add_css_class("muted-text")
        ver.set_margin_start(16)
        ver.set_margin_bottom(14)
        box.append(ver)
        return box

    # ------------------------------------------------------------------ Page 1: Dashboard (PikaOS Welcome + CachyOS Hello + NZXT Gauges)
    def _build_home_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        page.set_margin_top(22)
        page.set_margin_bottom(32)
        page.set_margin_start(28)
        page.set_margin_end(28)

        # Illustrated Flagship Hero Banner (PikaOS Welcome / CachyOS Hello style)
        hero_wrap = Gtk.Overlay()
        hero_wrap.add_css_class("hub-art-banner")
        hero_wrap.set_overflow(Gtk.Overflow.HIDDEN)

        wall_bg = Gtk.Picture()
        wall_bg.set_can_shrink(True)
        wall_bg.set_content_fit(Gtk.ContentFit.COVER)
        wall_path = resolve_asset_path("virtus-wallpaper.png")
        if wall_path is not None:
            wall_bg.set_filename(str(wall_path))
        hero_wrap.set_child(wall_bg)

        scrim = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        scrim.add_css_class("hub-art-scrim")
        scrim.append(load_brand_logo("virtus-os", 58))

        htxt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        htxt.set_hexpand(True)
        htxt.set_valign(Gtk.Align.CENTER)
        displays = detect_displays()
        disp_str = f"{displays[0].resolution} • {displays[0].refresh_hz}" if displays else self.static_hw.session_type
        t_lbl = Gtk.Label(label="Virtus OS Control Center", xalign=0)
        t_lbl.add_css_class("virtus-store-hero-title")
        s_lbl = Gtk.Label(label=f"{self.static_hw.cpu_model}  •  {self.static_hw.gpu_summary}  •  {disp_str}", xalign=0)
        s_lbl.add_css_class("virtus-store-hero-subtitle")
        s_lbl.set_ellipsize(3)

        pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for ptxt, pcls in (
            (f"Kernel {self.static_hw.kernel_release.split('-')[0]}", "readiness-pill-info"),
            (f"{self.static_hw.ram_total_gb} GB RAM", "readiness-pill"),
            ("Zero Snap", "readiness-pill-info"),
            ("Wayland", "readiness-pill"),
        ):
            pl = Gtk.Label(label=ptxt)
            pl.add_css_class(pcls)
            pills.append(pl)

        htxt.append(t_lbl)
        htxt.append(s_lbl)
        htxt.append(pills)
        scrim.append(htxt)

        mon_btn = Gtk.Button(label="Monitor Completo →")
        mon_btn.add_css_class("hero-outline-btn")
        mon_btn.set_valign(Gtk.Align.CENTER)
        mon_btn.connect("clicked", lambda *_: self._jump_tab("monitor"))
        scrim.append(mon_btn)
        hero_wrap.add_overlay(scrim)
        page.append(hero_wrap)

        # PikaOS Welcome / CachyOS Hello 3x2 Quick Action Tiles
        pgrid = Gtk.Grid()
        pgrid.set_column_homogeneous(True)
        pgrid.set_column_spacing(12)
        pgrid.set_row_spacing(12)
        quick_tiles = (
            ("input-gaming-symbolic", "pika-icon-badge", "Kit Gamer (1 Clique)", "Instale Steam, Luxmc, Sober e emuladores", lambda: self._jump_tab("gamer")),
            ("preferences-desktop-appearance-symbolic", "pika-icon-badge-cyan", "Aparência (Zorin Style)", "Troque layout, bolinhas, cores e animações", lambda: self._jump_tab("appearance")),
            ("preferences-system-symbolic", "pika-icon-badge", "Turbo & MangoHud", "Sysctl de baixa latência, Gamescope e FPS", lambda: self._jump_tab("tuning")),
            ("utilities-system-monitor-symbolic", "pika-icon-badge-green", "Telemetria ao Vivo", "Gráficos em tempo real de CPU, GPU e VRAM", lambda: self._jump_tab("monitor")),
            ("system-software-install-symbolic", "pika-icon-badge-cyan", "Virtus Store", "Flathub, pacotes .deb e atualizações do sistema", lambda: self._launch_store()),
            ("audio-volume-high-symbolic", "pika-icon-badge-green", "Sistema, Áudio & Ping", "Mixer PipeWire, gamepad, limpeza e processos", lambda: self._jump_tab("system")),
        )
        for idx, (ico, badge_cls, ttl, sub, cb) in enumerate(quick_tiles):
            tb = Gtk.Button()
            tb.add_css_class("pika-tile")
            tb.connect("clicked", lambda *_, fn=cb: fn())
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            badge = Gtk.Box()
            badge.add_css_class(badge_cls)
            badge.set_halign(Gtk.Align.CENTER)
            badge.set_valign(Gtk.Align.CENTER)
            im = Gtk.Image.new_from_icon_name(ico)
            im.set_pixel_size(20)
            im.set_halign(Gtk.Align.CENTER)
            im.set_valign(Gtk.Align.CENTER)
            im.set_hexpand(True)
            im.set_vexpand(True)
            badge.append(im)

            txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            txt.set_hexpand(True)
            txt.set_valign(Gtk.Align.CENTER)
            l1 = Gtk.Label(label=ttl, xalign=0); l1.add_css_class("virtus-card-title")
            l2 = Gtk.Label(label=sub, xalign=0); l2.add_css_class("virtus-card-desc"); l2.set_ellipsize(3)
            txt.append(l1); txt.append(l2)
            row.append(badge)
            row.append(txt)
            tb.set_child(row)
            pgrid.attach(tb, idx % 3, idx // 3, 1, 1)
        page.append(pgrid)

        # Contextual Scenario Profiles (Armoury Crate style)
        cur_prof = get_power_profile() or "balanced"
        sc_grid = Gtk.Grid()
        sc_grid.set_column_homogeneous(True)
        sc_grid.set_column_spacing(12)
        for col, (pid, title, sub, accent_hex) in enumerate(SCENARIO_PROFILES):
            btn = Gtk.Button()
            btn.add_css_class("scenario-card-active" if pid == cur_prof else "scenario-card")
            btn.connect("clicked", lambda *_, p=pid, ax=accent_hex, nm=title: self._activate_scenario(p, ax, nm))
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            tl = Gtk.Label(label=title, xalign=0)
            tl.add_css_class("virtus-card-title")
            sl = Gtk.Label(label=sub, xalign=0)
            sl.add_css_class("virtus-card-desc")
            box.append(tl)
            box.append(sl)
            btn.set_child(box)
            self.scenario_buttons[pid] = btn
            sc_grid.attach(btn, col, 0, 1, 1)
        page.append(sc_grid)

        # 4-Column Radial Arc Gauges (NZXT CAM style)
        g_grid = Gtk.Grid()
        g_grid.set_column_homogeneous(True)
        g_grid.set_column_spacing(14)
        for col, (key, kicker, color_hex) in enumerate(
            (("cpu", "CPU", "#7C5CFF"), ("gpu", "GPU", "#00E5FF"), ("vram", "VRAM", "#3B82F6"), ("ram", "RAM", "#27C93F"))
        ):
            card, gauge, val_lbl, _k_lbl, footer_lbl = create_radial_gauge_card(kicker, color_hex=color_hex)
            self.gauge_refs[key] = (gauge, val_lbl, footer_lbl)
            g_grid.attach(card, col, 0, 1, 1)
        page.append(g_grid)

        # Launchers & Jogos (Luxmc, Steam, Sober, Heroic, Lutris, RetroArch)
        lh = Gtk.Label(label="Seus Launchers & Jogos", xalign=0)
        lh.add_css_class("section-heading")
        page.append(lh)

        l_grid = Gtk.Grid()
        l_grid.set_column_homogeneous(True)
        l_grid.set_column_spacing(12)
        l_grid.set_row_spacing(12)
        for idx, entry in enumerate(detect_installed_launchers()[:6]):
            card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            card.add_css_class("virtus-card")

            local_name = ""
            if entry.icon_name and resolve_brand_icon_path(entry.icon_name) is not None:
                local_name = entry.icon_name
            elif entry.app_id and resolve_brand_icon_path(entry.app_id) is not None:
                local_name = entry.app_id

            if local_name:
                logo: Gtk.Widget = load_brand_logo(local_name, 42)
            else:
                slot = Gtk.Box()
                slot.set_size_request(42, 42)
                slot.append(create_app_monogram(entry.name, KIT_BRAND_COLORS.get(entry.app_id, "#3B82F6"), 42))
                if entry.icon_url and not self.smoke_test:
                    self.images.load_into_slot(entry.icon_url, slot, size=42)
                logo = slot

            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            info.set_hexpand(True)
            t = Gtk.Label(label=entry.name, xalign=0)
            t.add_css_class("virtus-card-title")
            s = Gtk.Label(label="Pronto para jogar" if entry.installed else "Disponível no Kit Gamer", xalign=0)
            s.add_css_class("virtus-card-desc")
            info.append(t)
            info.append(s)

            btn = Gtk.Button(label="▶ Jogar" if entry.installed else "Instalar")
            btn.add_css_class("virtus-btn-launch" if entry.installed else "virtus-btn-ghost")
            btn.set_valign(Gtk.Align.CENTER)
            if entry.installed:
                btn.connect("clicked", lambda *_, cmd=entry.launch_cmd, nm=entry.name: self._spawn_cmd(cmd, nm))
            else:
                btn.connect("clicked", lambda *_: self._jump_tab("gamer"))

            card.append(logo)
            card.append(info)
            card.append(btn)
            l_grid.attach(card, idx % 3, idx // 3, 1, 1)
        page.append(l_grid)

        # Clean Libadwaita PreferencesGroup Quick Actions
        quick_grp = Adw.PreferencesGroup()
        quick_grp.set_title("Ações Rápidas")

        audio = get_audio_state()
        audio_row = Adw.ActionRow()
        audio_row.set_title("Áudio PipeWire")
        audio_row.set_subtitle(f"{audio.sink_name} • Volume em {audio.sink_vol_pct}%")
        a_btn = Gtk.Button(label="Abrir Mixer")
        a_btn.add_css_class("virtus-btn-ghost")
        a_btn.set_valign(Gtk.Align.CENTER)
        a_btn.connect("clicked", lambda *_: self._jump_tab("system"))
        audio_row.add_suffix(a_btn)
        quick_grp.add(audio_row)

        mh_row = Adw.ActionRow()
        mh_row.set_title("Overlay FPS em Jogos (MangoHud)")
        mh_row.set_subtitle("Ativo" if self.mh_settings.enabled else "Desativado")
        mh_btn = Gtk.Button(label="MangoHud Studio")
        mh_btn.add_css_class("virtus-btn-ghost")
        mh_btn.set_valign(Gtk.Align.CENTER)
        mh_btn.connect("clicked", lambda *_: self._jump_tab("tuning"))
        mh_row.add_suffix(mh_btn)
        quick_grp.add(mh_row)

        page.append(quick_grp)
        return page

    def _activate_scenario(self, profile: str, accent_hex: str, title: str) -> None:
        ok, msg = set_power_profile(profile)
        for pid, b in self.scenario_buttons.items():
            b.remove_css_class("scenario-card-active")
            b.remove_css_class("scenario-card")
            b.add_css_class("scenario-card-active" if pid == profile else "scenario-card")
        apply_accent_override(accent_hex)
        self._save_pref("accent", accent_hex)
        self._show_toast(f"Modo {title} ativo!" if ok else msg)

    # ------------------------------------------------------------------ Page 2: Monitoramento (Mission Center)
    def _build_monitor_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        page.set_margin_top(22)
        page.set_margin_bottom(28)
        page.set_margin_start(28)
        page.set_margin_end(28)

        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        left_col.set_size_request(255, -1)

        resources = (
            ("cpu", "Processador (CPU)", "#7C5CFF"),
            ("gpu", "Placa de Vídeo (GPU)", "#00E5FF"),
            ("ram", "Memória RAM", "#27C93F"),
            ("disk", "SSD / Armazenamento", "#FFBD2E"),
            ("net", "Rede ao Vivo", "#EC4899"),
        )
        for key, label, color_hex in resources:
            btn = Gtk.Button()
            btn.add_css_class("mc-selector-row-active" if key == self.selected_resource else "mc-selector-row")
            btn.connect("clicked", lambda *_, k=key: self._select_mc_resource(k))

            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            tl = Gtk.Label(label=label, xalign=0)
            tl.add_css_class("virtus-card-title")
            tl.set_hexpand(True)
            vl = Gtk.Label(label="--")
            vl.add_css_class("virtus-card-tagline")
            top.append(tl)
            top.append(vl)

            mini = SparklineChart(color_hex=color_hex, max_points=28, height=34)
            inner.append(top)
            inner.append(mini)
            btn.set_child(inner)

            self.mc_selector_btns[key] = btn
            self.mc_selector_vals[key] = vl
            self.mc_mini_charts[key] = mini
            left_col.append(btn)

        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        right_col.set_hexpand(True)

        big_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        big_card.add_css_class("virtus-card")

        btop = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        b_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b_left.set_hexpand(True)
        self.mc_big_title = Gtk.Label(label="Processador (CPU)", xalign=0)
        self.mc_big_title.add_css_class("section-heading")
        self.mc_big_sub = Gtk.Label(label=self.static_hw.cpu_model, xalign=0)
        self.mc_big_sub.add_css_class("virtus-card-desc")
        self.mc_big_sub.set_ellipsize(3)
        b_left.append(self.mc_big_title)
        b_left.append(self.mc_big_sub)

        self.mc_big_value = Gtk.Label(label="--")
        self.mc_big_value.add_css_class("detail-title")
        btop.append(b_left)
        btop.append(self.mc_big_value)

        self.mc_big_chart = SparklineChart(color_hex="#7C5CFF", max_points=36, height=220)
        big_card.append(btop)
        big_card.append(self.mc_big_chart)
        right_col.append(big_card)

        dgrid = Gtk.Grid()
        dgrid.set_column_homogeneous(True)
        dgrid.set_column_spacing(12)
        dgrid.set_row_spacing(12)
        self.mc_detail_grid_labels = []
        for idx in range(6):
            c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            c.add_css_class("virtus-card")
            kl = Gtk.Label(label="Métrica", xalign=0)
            kl.add_css_class("virtus-card-tagline")
            vl = Gtk.Label(label="--", xalign=0)
            vl.add_css_class("virtus-card-title")
            c.append(kl)
            c.append(vl)
            self.mc_detail_grid_labels.append((kl, vl))
            dgrid.attach(c, idx % 3, idx // 3, 1, 1)
        right_col.append(dgrid)

        page.append(left_col)
        page.append(right_col)
        return page

    def _select_mc_resource(self, key: str) -> None:
        self.selected_resource = key
        for k, b in self.mc_selector_btns.items():
            b.remove_css_class("mc-selector-row-active")
            b.remove_css_class("mc-selector-row")
            b.add_css_class("mc-selector-row-active" if k == key else "mc-selector-row")
        self._refresh_mission_center_detail()

    def _refresh_mission_center_detail(self) -> None:
        t = self.last_telemetry
        if t is None or self.mc_big_chart is None or self.mc_big_title is None or self.mc_big_value is None or self.mc_big_sub is None:
            return

        meta = {
            "cpu": ("Processador (CPU)", self.static_hw.cpu_model, f"{t.cpu_pct:.0f}%", "#7C5CFF", [
                ("Utilização Atual", f"{t.cpu_pct:.1f}%"),
                ("Frequência Média", f"{t.cpu_mhz} MHz" if t.cpu_mhz else "Automática"),
                ("Temperatura", f"{t.cpu_temp_c:.0f}°C" if t.cpu_temp_c is not None else "N/A"),
                ("Pico da Sessão", f"{self.peaks['cpu']:.0f}%"),
                ("Núcleos / Threads", f"{self.static_hw.cpu_cores} Threads"),
                ("Sessão", self.static_hw.session_type),
            ]),
            "gpu": ("Placa de Vídeo (GPU)", self.static_hw.gpu_summary, f"{t.gpu_pct:.0f}%" if t.gpu_pct is not None else "N/A", "#00E5FF", [
                ("Uso da GPU", f"{t.gpu_pct:.0f}%" if t.gpu_pct is not None else "N/A"),
                ("VRAM Usada", f"{t.vram_used_gb:.2f} GB" if t.vram_used_gb is not None else "Compartilhada"),
                ("VRAM Total", f"{t.vram_total_gb:.0f} GB" if t.vram_total_gb is not None else "Sistema"),
                ("Temperatura GPU", f"{t.gpu_temp_c:.0f}°C" if t.gpu_temp_c is not None else "N/A"),
                ("Pico da Sessão", f"{self.peaks['gpu']:.0f}%"),
                ("Vendor / API", f"{self.static_hw.gpu_vendor.upper()} • Vulkan"),
            ]),
            "ram": ("Memória RAM & Swap", f"{t.ram_total_gb:.1f} GB Instalados", f"{t.ram_pct:.0f}%", "#27C93F", [
                ("RAM em Uso", f"{t.ram_used_gb:.1f} GB"),
                ("RAM Livre", f"{max(0.0, t.ram_total_gb - t.ram_used_gb):.1f} GB"),
                ("RAM Total", f"{t.ram_total_gb:.1f} GB"),
                ("Pico de RAM", f"{self.peaks['ram']:.0f}%"),
                ("Swap Usado", f"{t.swap_used_gb:.1f} GB"),
                ("Swap Total", f"{t.swap_total_gb:.1f} GB"),
            ]),
            "disk": ("SSD / Armazenamento (/)", "Partição principal do sistema", f"{t.disk_pct:.0f}%", "#FFBD2E", [
                ("Espaço Usado", f"{t.disk_used_gb:.1f} GB"),
                ("Espaço Livre", f"{max(0.0, t.disk_total_gb - t.disk_used_gb):.1f} GB"),
                ("Capacidade Total", f"{t.disk_total_gb:.1f} GB"),
                ("Ocupação", f"{t.disk_pct:.1f}%"),
                ("Sistema de Arquivos", "Linux Root /"),
                ("Cache Usuário", f"{get_user_cache_stats()['total_mb']:.1f} MB"),
            ]),
            "net": ("Rede ao Vivo", "Interfaces ativas (exceto loopback)", f"↓ {t.net_rx_kbps:.0f} KB/s", "#EC4899", [
                ("Download (RX)", f"{t.net_rx_kbps:.1f} KB/s"),
                ("Upload (TX)", f"{t.net_tx_kbps:.1f} KB/s"),
                ("Total Combinado", f"{t.net_rx_kbps + t.net_tx_kbps:.1f} KB/s"),
                ("TCP Congestion", "BBR / FQ"),
                ("Kernel", self.static_hw.kernel_release.split("-")[0]),
                ("Status", "Conectado"),
            ]),
        }
        title, sub, big_val, color_hex, cells = meta[self.selected_resource]
        self.mc_big_title.set_text(title)
        self.mc_big_sub.set_text(sub)
        self.mc_big_value.set_text(big_val)
        self.mc_big_chart.set_values(self.history[self.selected_resource], color_hex=color_hex)

        for (kl, vl), (k_txt, v_txt) in zip(self.mc_detail_grid_labels, cells):
            kl.set_text(k_txt)
            vl.set_text(v_txt)

    def _on_telemetry_tick(self) -> bool:
        self._update_telemetry()
        return True

    def _update_telemetry(self) -> None:
        t = self.sampler.sample()
        self.last_telemetry = t
        self.peaks["cpu"] = max(self.peaks["cpu"], t.cpu_pct)
        if t.gpu_pct is not None:
            self.peaks["gpu"] = max(self.peaks["gpu"], t.gpu_pct)
        self.peaks["ram"] = max(self.peaks["ram"], t.ram_pct)

        vis = self.stack.get_visible_child_name() or "home"

        # Always keep rolling telemetry history updated cheaply
        net_pct = min(100.0, max(3.0, (t.net_rx_kbps + t.net_tx_kbps) / 40.0))
        samples = {
            "cpu": t.cpu_pct,
            "gpu": t.gpu_pct if t.gpu_pct is not None else 0.0,
            "ram": t.ram_pct,
            "disk": t.disk_pct,
            "net": net_pct,
        }
        for k, val in samples.items():
            hist = self.history[k]
            if not hist and val > 0.0:
                hist.extend([val] * 35)
            hist.append(val)
            if len(hist) > 36:
                del hist[0]

        # Redraw heavy widgets ONLY for the currently visible tab
        if vis == "home":
            if "cpu" in self.gauge_refs:
                g, v, f = self.gauge_refs["cpu"]
                g.set_value(t.cpu_pct / 100.0)
                v.set_text(f"{t.cpu_pct:.0f}%")
                ct = f" • {t.cpu_temp_c:.0f}°C" if t.cpu_temp_c is not None else ""
                f.set_text(f"{t.cpu_mhz} MHz{ct}")

            if "gpu" in self.gauge_refs:
                g, v, f = self.gauge_refs["gpu"]
                gp = t.gpu_pct if t.gpu_pct is not None else 0.0
                g.set_value(gp / 100.0)
                v.set_text(f"{gp:.0f}%" if t.gpu_pct is not None else "N/A")
                gt = f"{t.gpu_temp_c:.0f}°C" if t.gpu_temp_c is not None else "Mesa"
                f.set_text(f"Temp {gt} • Pico {self.peaks['gpu']:.0f}%")

            if "vram" in self.gauge_refs:
                g, v, f = self.gauge_refs["vram"]
                if t.vram_used_gb is not None and t.vram_total_gb:
                    g.set_value(t.vram_used_gb / t.vram_total_gb)
                    v.set_text(f"{t.vram_used_gb:.1f}")
                    f.set_text(f"de {t.vram_total_gb:.0f} GB VRAM")
                else:
                    g.set_value(0.15)
                    v.set_text("--")
                    f.set_text("VRAM Compartilhada")

            if "ram" in self.gauge_refs:
                g, v, f = self.gauge_refs["ram"]
                g.set_value(t.ram_pct / 100.0)
                v.set_text(f"{t.ram_pct:.0f}%")
                f.set_text(f"{t.ram_used_gb:.1f} / {t.ram_total_gb:.0f} GB")

        if vis == "monitor":
            for k, val in samples.items():
                if k in self.mc_mini_charts:
                    self.mc_mini_charts[k].push_value(val)
            if "cpu" in self.mc_selector_vals:
                self.mc_selector_vals["cpu"].set_text(f"{t.cpu_pct:.0f}%")
                self.mc_selector_vals["gpu"].set_text(f"{t.gpu_pct:.0f}%" if t.gpu_pct is not None else "N/A")
                self.mc_selector_vals["ram"].set_text(f"{t.ram_pct:.0f}%")
                self.mc_selector_vals["disk"].set_text(f"{t.disk_pct:.0f}%")
                self.mc_selector_vals["net"].set_text(f"↓ {t.net_rx_kbps:.0f} KB/s")
            self._refresh_mission_center_detail()

    # ------------------------------------------------------------------ Page 3: Turbo & Jogos (Adw Groups + MangoHud Studio)
    def _build_tuning_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22)
        page.set_margin_top(24)
        page.set_margin_bottom(32)
        page.set_margin_start(28)
        page.set_margin_end(28)

        # 1-Click GPU Driver Manager Card (NVIDIA / AMD / Mesa Vulkan)
        drv = detect_gpu_driver_status()
        drv_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        drv_card.add_css_class("virtus-card")

        badge = Gtk.Box()
        badge.add_css_class("pika-icon-badge")
        badge.set_valign(Gtk.Align.CENTER)
        dic = Gtk.Image.new_from_icon_name("preferences-desktop-display-symbolic" if Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).has_icon("preferences-desktop-display-symbolic") else "video-display-symbolic")
        dic.set_pixel_size(22)
        dic.set_hexpand(True)
        dic.set_vexpand(True)
        badge.append(dic)

        d_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        d_info.set_hexpand(True)
        d_title = Gtk.Label(label=f"Gerenciador de Drivers GPU • {drv.gpu_name}", xalign=0)
        d_title.add_css_class("virtus-card-title")
        d_title.set_ellipsize(3)
        d_sub = Gtk.Label(label=drv.summary, xalign=0)
        d_sub.add_css_class("virtus-card-desc")
        d_sub.set_wrap(True)

        d_pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for ptxt, pcls in (
            (f"Kernel: {drv.active_driver}", "virtus-tag"),
            ("Vulkan 64-bit ✓" if drv.vulkan_ready else "Vulkan Pendente", "status-pill-ok" if drv.vulkan_ready else "virtus-tag"),
            ("Multilib 32-bit ✓" if drv.multilib_vulkan else "32-bit Opcional", "status-pill-ok" if drv.multilib_vulkan else "virtus-tag"),
        ):
            pl = Gtk.Label(label=ptxt)
            pl.add_css_class(pcls)
            d_pills.append(pl)

        d_info.append(d_title)
        d_info.append(d_sub)
        d_info.append(d_pills)

        d_btns = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        d_btns.set_valign(Gtk.Align.CENTER)
        is_nv = drv.vendor == "NVIDIA"
        drv_mode = "nvidia" if is_nv else "mesa"
        drv_btn_lbl = "Instalar Driver NVIDIA" if is_nv else "Garantir Mesa Vulkan 32/64"
        drv_btn = Gtk.Button(label=drv_btn_lbl)
        drv_btn.add_css_class("virtus-btn-primary")
        drv_btn.connect(
            "clicked",
            lambda b, m=drv_mode: (
                b.set_sensitive(False),
                self._show_toast("Aplicando drivers de GPU..."),
                install_gpu_driver_async(m, lambda _ok, msg: (b.set_sensitive(True), self._show_toast(msg))),
            ),
        )
        vk_btn = Gtk.Button(label="Testar Vulkan")
        vk_btn.add_css_class("virtus-btn-ghost")
        vk_btn.connect(
            "clicked",
            lambda *_: install_gpu_driver_async("test_vulkan", lambda _ok, msg: self._show_toast(msg)),
        )
        d_btns.append(drv_btn)
        d_btns.append(vk_btn)

        drv_card.append(badge)
        drv_card.append(d_info)
        drv_card.append(d_btns)
        page.append(drv_card)

        # Native Libadwaita GPU & Wayland Group
        gpu_grp = Adw.PreferencesGroup()
        gpu_grp.set_title(GLib.markup_escape_text("GPU & Compositor Wayland", -1))
        gpu_grp.set_description(GLib.markup_escape_text(self.static_hw.gpu_summary, -1))
        for pk, t_txt, d_txt, kw in (
            ("vrr", "VRR / FreeSync", "Sincroniza taxa de Hz do monitor com o FPS do jogo", None),
            ("allow_tearing", "Baixa Latência (Allow Tearing)", "Input lag mínimo em jogos competitivos em tela cheia", ("kwinrc", "Compositing", "AllowTearing")),
            ("shader_cache", "Pré-cache de Shaders Vulkan", "Evita engasgos de compilação no Proton / DXVK", None),
            ("night_light", "Modo Noturno (Filtro de Luz Azul)", "Reduz cansaço visual em sessões longas à noite", None),
        ):
            gpu_grp.add(self._make_adw_switch_row(pk, t_txt, d_txt, kw))
        page.append(gpu_grp)

        # Native Libadwaita Kernel & Sysctl Group (clean, NO box-in-box!)
        kern_grp = Adw.PreferencesGroup()
        kern_grp.set_title(GLib.markup_escape_text("Kernel & Sysctl Gamer (CachyOS / Virtus Profile)", -1))
        kern_grp.set_description("Parâmetros reais lidos do kernel neste momento")
        for k_name, val, note, ok in read_sysctl_gaming_status():
            row = Adw.ActionRow()
            row.set_use_markup(False)
            row.set_title(f"{k_name} = {val}")
            row.set_subtitle(note)
            pill = Gtk.Label(label="OTIMIZADO" if ok else "NA ISO")
            pill.add_css_class("status-pill-ok" if ok else "status-pill-warn")
            pill.set_valign(Gtk.Align.CENTER)
            row.add_suffix(pill)
            kern_grp.add(row)
        page.append(kern_grp)

        # MangoHud Studio
        mh_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        mh_card.add_css_class("virtus-card")
        mh_head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        mh_head_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        mh_head_txt.set_hexpand(True)
        mh_title = Gtk.Label(label="MangoHud Studio — Overlay em Jogos", xalign=0)
        mh_title.add_css_class("virtus-card-title")
        mh_sub = Gtk.Label(label="Personalize FPS, frametime e temperaturas (~/.config/MangoHud/MangoHud.conf).", xalign=0)
        mh_sub.add_css_class("virtus-card-desc")
        mh_head_txt.append(mh_title)
        mh_head_txt.append(mh_sub)

        mh_enable = Gtk.Switch()
        mh_enable.set_valign(Gtk.Align.CENTER)
        mh_enable.set_active(self.mh_settings.enabled)
        mh_enable.connect("notify::active", lambda w, _p: self._set_mh_field("enabled", w.get_active()))

        mh_save = Gtk.Button(label="Salvar MangoHud")
        mh_save.add_css_class("virtus-btn-primary")
        mh_save.set_valign(Gtk.Align.CENTER)
        mh_save.connect("clicked", lambda *_: (write_mangohud_settings(self.mh_settings), self._show_toast("MangoHud salvo com sucesso!")))

        mh_head.append(mh_head_txt)
        mh_head.append(Gtk.Label(label="Ativo"))
        mh_head.append(mh_enable)
        mh_head.append(mh_save)
        mh_card.append(mh_head)

        studio_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        ctrl_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        ctrl_col.set_hexpand(True)

        toggles_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        for fk, lt in (("fps", "FPS"), ("frametime", "Frametime"), ("temps", "Temps CPU/GPU"), ("vram", "VRAM / RAM")):
            chk = Gtk.CheckButton(label=lt)
            chk.set_active(bool(getattr(self.mh_settings, fk)))
            chk.connect("toggled", lambda w, f=fk: self._set_mh_field(f, w.get_active()))
            toggles_row.append(chk)
        ctrl_col.append(toggles_row)

        lim_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        lim_row.append(Gtk.Label(label="Limite FPS:"))
        lim_track = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        lim_track.add_css_class("segmented-track")
        for val, txt in ((0, "Sem limite"), (60, "60"), (120, "120"), (144, "144"), (165, "165"), (240, "240")):
            b = Gtk.Button(label=txt)
            b.add_css_class("segmented-btn-active" if self.mh_settings.fps_limit == val else "segmented-btn")
            b.connect("clicked", lambda *_, v=val: self._set_mh_limit(v))
            self.mh_limit_btns[val] = b
            lim_track.append(b)
        lim_row.append(lim_track)
        ctrl_col.append(lim_row)

        pos_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        pos_row.append(Gtk.Label(label="Posição:"))
        pos_track = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        pos_track.add_css_class("segmented-track")
        for pid, txt in (("top-left", "Sup. Esq"), ("top-right", "Sup. Dir"), ("bottom-left", "Inf. Esq"), ("bottom-right", "Inf. Dir")):
            b = Gtk.Button(label=txt)
            b.add_css_class("segmented-btn-active" if self.mh_settings.position == pid else "segmented-btn")
            b.connect("clicked", lambda *_, p=pid: self._set_mh_pos(p))
            self.mh_pos_btns[pid] = b
            pos_track.append(b)
        pos_row.append(pos_track)
        ctrl_col.append(pos_row)

        sliders_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        f_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        f_box.set_hexpand(True)
        f_box.append(Gtk.Label(label="Tamanho da Fonte", xalign=0))
        f_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 16, 32, 1)
        f_scale.set_value(self.mh_settings.font_size)
        f_scale.connect("value-changed", lambda w: self._set_mh_field("font_size", int(w.get_value())))
        f_box.append(f_scale)

        a_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        a_box.set_hexpand(True)
        a_box.append(Gtk.Label(label="Opacidade do Fundo", xalign=0))
        a_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.1, 0.9, 0.05)
        a_scale.set_value(self.mh_settings.bg_alpha)
        a_scale.connect("value-changed", lambda w: self._set_mh_field("bg_alpha", round(w.get_value(), 2)))
        a_box.append(a_scale)

        sliders_row.append(f_box)
        sliders_row.append(a_box)
        ctrl_col.append(sliders_row)

        prev_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        prev_box.set_size_request(255, -1)
        p_cap = Gtk.Label(label="PRÉVIA DO HUD", xalign=0)
        p_cap.add_css_class("virtus-card-tagline")
        prev_box.append(p_cap)
        self.mh_preview_lbl = Gtk.Label(xalign=0, yalign=0)
        self.mh_preview_lbl.add_css_class("mango-preview")
        prev_box.append(self.mh_preview_lbl)

        studio_row.append(ctrl_col)
        studio_row.append(prev_box)
        mh_card.append(studio_row)
        page.append(mh_card)
        self._refresh_mango_preview()

        # Gamescope & Steam Builder
        gs_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        gs_card.add_css_class("virtus-card")
        gs_title = Gtk.Label(label="Construtor Steam / Heroic (Gamescope + GameMode)", xalign=0)
        gs_title.add_css_class("virtus-card-title")
        gs_card.append(gs_title)

        opts_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        res_track = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        res_track.add_css_class("segmented-track")
        for rkey, rtxt in (("native", "Nativo"), ("1080p", "1080p"), ("1440p", "1440p"), ("4k", "4K")):
            b = Gtk.Button(label=rtxt)
            b.add_css_class("segmented-btn-active" if self.gs_res == rkey else "segmented-btn")
            b.connect("clicked", lambda *_, k=rkey: self._set_gs_res(k))
            self.gs_res_btns[rkey] = b
            res_track.append(b)
        opts_row.append(res_track)

        up_track = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        up_track.add_css_class("segmented-track")
        for ukey, utxt in (("off", "Sem Upscale"), ("fsr", "AMD FSR"), ("nis", "NVIDIA NIS")):
            b = Gtk.Button(label=utxt)
            b.add_css_class("segmented-btn-active" if self.gs_upscale == ukey else "segmented-btn")
            b.connect("clicked", lambda *_, k=ukey: self._set_gs_up(k))
            self.gs_up_btns[ukey] = b
            up_track.append(b)
        opts_row.append(up_track)

        hdr_chk = Gtk.CheckButton(label="HDR")
        hdr_chk.connect("toggled", lambda w: (setattr(self, "gs_hdr", w.get_active()), self._refresh_gs_cmd()))
        gm_chk = Gtk.CheckButton(label="GameMode")
        gm_chk.set_active(True)
        gm_chk.connect("toggled", lambda w: (setattr(self, "gs_gamemode", w.get_active()), self._refresh_gs_cmd()))
        mh_chk = Gtk.CheckButton(label="MangoHud")
        mh_chk.set_active(True)
        mh_chk.connect("toggled", lambda w: (setattr(self, "gs_mangohud", w.get_active()), self._refresh_gs_cmd()))
        opts_row.append(hdr_chk)
        opts_row.append(gm_chk)
        opts_row.append(mh_chk)
        gs_card.append(opts_row)

        cmd_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.gs_cmd_lbl = Gtk.Label(xalign=0)
        self.gs_cmd_lbl.add_css_class("virtus-code-box")
        self.gs_cmd_lbl.set_hexpand(True)
        self.gs_cmd_lbl.set_selectable(True)
        copy_btn = Gtk.Button(label="Copiar Comando")
        copy_btn.add_css_class("virtus-btn-primary")
        copy_btn.connect("clicked", lambda *_: self._copy_text(self.gs_cmd_lbl.get_text() if self.gs_cmd_lbl else "", "Comando copiado!"))
        cmd_row.append(self.gs_cmd_lbl)
        cmd_row.append(copy_btn)
        gs_card.append(cmd_row)
        page.append(gs_card)
        self._refresh_gs_cmd()

        return page

    def _set_mh_field(self, field: str, value: object) -> None:
        setattr(self.mh_settings, field, value)
        self._refresh_mango_preview()

    def _set_mh_limit(self, val: int) -> None:
        self.mh_settings.fps_limit = val
        for k, b in self.mh_limit_btns.items():
            b.remove_css_class("segmented-btn-active")
            b.remove_css_class("segmented-btn")
            b.add_css_class("segmented-btn-active" if k == val else "segmented-btn")
        self._refresh_mango_preview()

    def _set_mh_pos(self, pos: str) -> None:
        self.mh_settings.position = pos
        for k, b in self.mh_pos_btns.items():
            b.remove_css_class("segmented-btn-active")
            b.remove_css_class("segmented-btn")
            b.add_css_class("segmented-btn-active" if k == pos else "segmented-btn")
        self._refresh_mango_preview()

    def _refresh_mango_preview(self) -> None:
        if self.mh_preview_lbl is None:
            return
        if not self.mh_settings.enabled:
            self.mh_preview_lbl.set_text("HUD DESATIVADO\n(no_display)")
            return
        lines = [f"POS: {self.mh_settings.position} • {self.mh_settings.font_size}px"]
        if self.mh_settings.fps:
            lim = f" (cap {self.mh_settings.fps_limit})" if self.mh_settings.fps_limit else ""
            lines.append(f"D3D12   144 FPS{lim}")
        if self.mh_settings.frametime:
            lines.append("FT      6.9 ms  ▃▃▃▄▃▃")
        if self.mh_settings.temps:
            lines.append("GPU     62%  58°C")
            lines.append("CPU     31%  54°C")
        if self.mh_settings.vram:
            lines.append("VRAM    4.2 / 8.0 GB")
        self.mh_preview_lbl.set_text("\n".join(lines))

    def _set_gs_res(self, key: str) -> None:
        self.gs_res = key
        for k, b in self.gs_res_btns.items():
            b.remove_css_class("segmented-btn-active")
            b.remove_css_class("segmented-btn")
            b.add_css_class("segmented-btn-active" if k == key else "segmented-btn")
        self._refresh_gs_cmd()

    def _set_gs_up(self, key: str) -> None:
        self.gs_upscale = key
        for k, b in self.gs_up_btns.items():
            b.remove_css_class("segmented-btn-active")
            b.remove_css_class("segmented-btn")
            b.add_css_class("segmented-btn-active" if k == key else "segmented-btn")
        self._refresh_gs_cmd()

    def _refresh_gs_cmd(self) -> None:
        if self.gs_cmd_lbl is None:
            return
        parts: list[str] = []
        if self.gs_gamemode:
            parts.append("gamemoderun")
        if self.gs_res != "native" or self.gs_upscale != "off" or self.gs_hdr:
            gs = ["gamescope", "-f"]
            if self.gs_res == "1080p":
                gs.extend(["-W", "1920", "-H", "1080"])
            elif self.gs_res == "1440p":
                gs.extend(["-W", "2560", "-H", "1440"])
            elif self.gs_res == "4k":
                gs.extend(["-W", "3840", "-H", "2160"])
            if self.gs_upscale in ("fsr", "nis"):
                gs.extend(["-F", self.gs_upscale])
            if self.gs_hdr:
                gs.append("--hdr-enabled")
            if self.gs_mangohud:
                gs.append("--mangoapp")
            parts.extend(gs)
            parts.append("--")
        elif self.gs_mangohud:
            parts.append("mangohud")
        parts.append("%command%")
        self.gs_cmd_lbl.set_text(" ".join(parts))

    # ------------------------------------------------------------------ Page 4: Kit Gamer (Garuda Gamer Batch Installer)
    def _build_gamer_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        page.set_margin_top(24)
        page.set_margin_bottom(32)
        page.set_margin_start(28)
        page.set_margin_end(28)

        top_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        top_card.add_css_class("virtus-card")
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        info.set_hexpand(True)
        t = Gtk.Label(label="Kit Gamer — Instalação em Lote", xalign=0)
        t.add_css_class("virtus-card-title")
        d = Gtk.Label(label="Marque launchers, emuladores e ferramentas de performance para instalar tudo de uma vez.", xalign=0)
        d.add_css_class("virtus-card-desc")
        info.append(t)
        info.append(d)
        top_card.append(info)

        kit_btn = Gtk.Button(label="Kit Essencial")
        kit_btn.add_css_class("virtus-btn-ghost")
        kit_btn.connect("clicked", lambda *_: self._select_essential_kit())

        clr_btn = Gtk.Button(label="Limpar")
        clr_btn.add_css_class("virtus-btn-ghost")
        clr_btn.connect("clicked", lambda *_: [chk.set_active(False) for chk in self.kit_checks.values()])

        self.kit_install_btn = Gtk.Button(label="Instalar Selecionados")
        self.kit_install_btn.add_css_class("virtus-btn-primary")
        self.kit_install_btn.connect("clicked", lambda *_: self._install_selected_kit())

        top_card.append(kit_btn)
        top_card.append(clr_btn)
        top_card.append(self.kit_install_btn)
        page.append(top_card)

        for cat in ("Launchers", "Emuladores", "Ferramentas"):
            ch = Gtk.Label(label=cat, xalign=0)
            ch.add_css_class("section-heading")
            page.append(ch)

            grid = Gtk.Grid()
            grid.set_column_homogeneous(True)
            grid.set_column_spacing(12)
            grid.set_row_spacing(12)
            items = [it for it in GARUDA_GAMER_KIT if it.category == cat]
            for idx, item in enumerate(items):
                grid.attach(self._build_gamer_kit_card(item), idx % 3, idx // 3, 1, 1)
            page.append(grid)

        return page

    def _build_gamer_kit_card(self, item: GamerKitItem) -> Gtk.Widget:
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        card.add_css_class("virtus-card")

        brand_col = KIT_BRAND_COLORS.get(item.id, "#4F46E5")
        resolved_key = ""
        if item.icon_name and resolve_brand_icon_path(item.icon_name) is not None:
            resolved_key = item.icon_name
        elif item.flathub_id and resolve_brand_icon_path(item.flathub_id) is not None:
            resolved_key = item.flathub_id

        if resolved_key:
            logo: Gtk.Widget = load_brand_logo(resolved_key, 42)
        else:
            slot = Gtk.Box()
            slot.set_size_request(42, 42)
            slot.set_halign(Gtk.Align.CENTER)
            slot.set_valign(Gtk.Align.CENTER)
            slot.append(create_app_monogram(item.name, brand_col, 42))

            if item.flathub_id and not self.smoke_test:
                def on_detail(detail: AppDetail | None, _err: str | None) -> None:
                    if detail and detail.icon_url and slot.get_parent() is not None:
                        self.images.load_into_slot(detail.icon_url, slot, size=42)

                self.api.fetch_detail_async(item.flathub_id, None, on_detail)
            logo = slot

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        info.set_hexpand(True)
        nm = Gtk.Label(label=item.name, xalign=0)
        nm.add_css_class("virtus-card-title")
        sm = Gtk.Label(label=item.summary, xalign=0)
        sm.add_css_class("virtus-card-desc")
        sm.set_wrap(True)
        info.append(nm)
        info.append(sm)

        card.append(logo)
        card.append(info)
        if item.id in self.kit_installed:
            pill = Gtk.Label(label="Instalado ✓")
            pill.add_css_class("status-pill-ok")
            pill.set_valign(Gtk.Align.CENTER)
            card.append(pill)
        else:
            chk = Gtk.CheckButton()
            chk.set_valign(Gtk.Align.CENTER)
            self.kit_checks[item.id] = chk
            card.append(chk)

        return card

    def _select_essential_kit(self) -> None:
        count = 0
        for item in GARUDA_GAMER_KIT:
            if item.essential and item.id in self.kit_checks:
                self.kit_checks[item.id].set_active(True)
                count += 1
        self._show_toast(f"{count} itens essenciais selecionados." if count else "Todos os itens essenciais já estão instalados!")

    def _install_selected_kit(self) -> None:
        if self._kit_installing:
            return
        selected = [it for it in GARUDA_GAMER_KIT if it.id in self.kit_checks and self.kit_checks[it.id].get_active()]
        if not selected:
            self._show_toast("Marque ao menos um aplicativo para instalar.")
            return

        self._kit_installing = True
        if self.kit_install_btn:
            self.kit_install_btn.set_sensitive(False)
            self.kit_install_btn.set_label(f"Instalando ({len(selected)})...")
        self._show_toast(f"Instalando {len(selected)} aplicativo(s)...")

        def worker() -> None:
            flatpaks = [it.id for it in selected if it.source == "flatpak"]
            debs = [it.id for it in selected if it.source == "deb"]
            errors: list[str] = []

            if flatpaks and shutil.which("flatpak"):
                proc = subprocess.run(
                    ["flatpak", "install", "-y", "--noninteractive", "flathub", *flatpaks],
                    capture_output=True,
                    text=True,
                    timeout=900,
                    check=False,
                )
                if proc.returncode != 0:
                    errors.append("Alguns Flatpaks falharam")
            if debs and shutil.which("pkexec") and shutil.which("apt-get"):
                proc = subprocess.run(
                    ["pkexec", "apt-get", "install", "-y", *debs],
                    capture_output=True,
                    text=True,
                    timeout=900,
                    check=False,
                )
                if proc.returncode != 0:
                    errors.append("Instalação .deb cancelada ou falhou")

            def finish() -> bool:
                self._kit_installing = False
                if self.kit_install_btn:
                    self.kit_install_btn.set_sensitive(True)
                    self.kit_install_btn.set_label("Instalar Selecionados")
                self.kit_installed = detect_gamer_kit_installed()
                self._show_toast("Instalação concluída!" if not errors else "; ".join(errors))
                return False

            GLib.idle_add(finish)

        threading.Thread(target=worker, daemon=True).start()

    # ------------------------------------------------------------------ Page 5: Aparência (Zorin + Adw.PreferencesGroup)
    def _build_layout_thumbnail(self, lkey: str) -> Gtk.Box:
        canvas = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        canvas.add_css_class("mini-desk-canvas")
        canvas.set_overflow(Gtk.Overflow.HIDDEN)

        if lkey in ("virtus", "minimal"):
            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            top.add_css_class("mini-panel-strip")
            top.append(Gtk.Label(label="● ○"))
            sp = Gtk.Box(); sp.set_hexpand(True); top.append(sp)
            top.append(Gtk.Label(label="12:30"))
            canvas.append(top)

        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        mid.set_vexpand(True)
        mid.set_valign(Gtk.Align.CENTER)
        mid.set_halign(Gtk.Align.CENTER)
        win = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        win.add_css_class("mini-win-box")
        win.set_margin_top(4)
        win.set_margin_start(6)
        dot = Gtk.Label(label="● ● ●")
        dot.add_css_class("virtus-card-desc")
        dot.set_valign(Gtk.Align.START)
        win.append(dot)
        mid.append(win)
        canvas.append(mid)

        if lkey in ("virtus", "minimal"):
            dock_wrap = Gtk.Box()
            dock_wrap.set_halign(Gtk.Align.CENTER)
            dock_wrap.set_margin_bottom(5)
            dock = Gtk.Box()
            dock.add_css_class("mini-dock-pill")
            dock.append(Gtk.Label(label="■ ■ ■ ■"))
            dock_wrap.append(dock)
            canvas.append(dock_wrap)
        else:
            bot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            bot.add_css_class("mini-panel-strip")
            if lkey == "windows":
                sp_l = Gtk.Box(); sp_l.set_hexpand(True); bot.append(sp_l)
                bot.append(Gtk.Label(label="⊞  ■ ■ ■"))
                sp_r = Gtk.Box(); sp_r.set_hexpand(True); bot.append(sp_r)
            else:
                bot.append(Gtk.Label(label="⊞ Menu"))
                sp_r = Gtk.Box(); sp_r.set_hexpand(True); bot.append(sp_r)
                bot.append(Gtk.Label(label="12:30"))
            canvas.append(bot)

        return canvas

    def _build_appearance_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        page.set_margin_top(24)
        page.set_margin_bottom(32)
        page.set_margin_start(28)
        page.set_margin_end(28)

        lh = Gtk.Label(label="Layouts do Desktop (Estilo Zorin Appearance)", xalign=0)
        lh.add_css_class("section-heading")
        page.append(lh)

        lgrid = Gtk.Grid()
        lgrid.set_column_homogeneous(True)
        lgrid.set_column_spacing(12)
        lgrid.set_row_spacing(12)
        cur_layout = str(self.prefs.get("layout_preset", "virtus"))
        for col, (lkey, ltitle, ldesc) in enumerate(LAYOUT_PRESETS):
            b = Gtk.Button()
            b.add_css_class("zorin-layout-card-active" if cur_layout == lkey else "zorin-layout-card")
            b.connect("clicked", lambda *_, k=lkey, nm=ltitle: self._apply_layout_preset(k, nm))
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            inner.append(self._build_layout_thumbnail(lkey))
            tl = Gtk.Label(label=ltitle, xalign=0)
            tl.add_css_class("virtus-card-title")
            dl = Gtk.Label(label=ldesc, xalign=0)
            dl.add_css_class("virtus-card-desc")
            dl.set_wrap(True)
            inner.append(tl)
            inner.append(dl)
            b.set_child(inner)
            self.layout_buttons[lkey] = b
            lgrid.attach(b, col % 2, col // 2, 1, 1)
        page.append(lgrid)

        self.mini_preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.mini_preview_box.add_css_class("mini-desktop-frame")
        self._rebuild_mini_desktop_preview()
        page.append(self.mini_preview_box)

        # Native Libadwaita Personalization Group
        vis_grp = Adw.PreferencesGroup()
        vis_grp.set_title(GLib.markup_escape_text("Personalização & Controles", -1))

        acc_row = Adw.ActionRow()
        acc_row.set_title("Cor de Destaque")
        acc_row.set_subtitle("Aplicada ao vivo em toda a interface")
        cur_acc = str(self.prefs.get("accent", "#6E4BFF"))
        swatches = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        swatches.set_valign(Gtk.Align.CENTER)
        for idx, (hx, nm) in enumerate(ACCENT_SWATCHES):
            b = Gtk.Button()
            b.add_css_class("accent-swatch")
            b.add_css_class(f"swatch-{idx}")
            if hx.lower() == cur_acc.lower():
                b.add_css_class("accent-swatch-active")
            b.set_tooltip_text(nm)
            b.connect("clicked", lambda *_, h=hx, n=nm: self._apply_accent(h, n))
            self.swatch_buttons[hx] = b
            swatches.append(b)
        acc_row.add_suffix(swatches)
        vis_grp.add(acc_row)

        side_row = Adw.ActionRow()
        side_row.set_title("Botões Vermelho / Amarelo / Verde")
        side_row.set_subtitle("Posição das bolinhas nas barras de janela")
        side_track = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        side_track.add_css_class("segmented-track")
        side_track.set_valign(Gtk.Align.CENTER)
        cur_side = str(self.prefs.get("traffic_side", "left"))
        for skey, stxt in (("left", "Esquerda"), ("right", "Direita")):
            b = Gtk.Button(label=stxt)
            b.add_css_class("segmented-btn-active" if cur_side == skey else "segmented-btn")
            b.connect("clicked", lambda *_, s=skey: self._apply_traffic_side(s))
            self.side_buttons[skey] = b
            side_track.append(b)
        side_row.add_suffix(side_track)
        vis_grp.add(side_row)

        spd_row = Adw.ActionRow()
        spd_row.set_title("Velocidade das Animações")
        spd_row.set_subtitle(f"{float(self.prefs.get('animation_factor', 0.75)):.2f}x (KWin Wayland)")
        spd_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.25, 1.50, 0.05)
        spd_scale.set_size_request(210, -1)
        spd_scale.set_valign(Gtk.Align.CENTER)
        spd_scale.set_value(float(self.prefs.get("animation_factor", 0.75)))
        spd_scale.connect(
            "value-changed",
            lambda w: (
                spd_row.set_subtitle(f"{w.get_value():.2f}x (KWin Wayland)"),
                self._save_pref("animation_factor", round(w.get_value(), 2)),
                self._kwrite("kwinrc", "KDE", "AnimationDurationFactor", f"{w.get_value():.2f}"),
            ),
        )
        spd_row.add_suffix(spd_scale)
        vis_grp.add(spd_row)

        dock_row = Adw.ActionRow()
        dock_row.set_title("Tamanho do Dock Inferior")
        dock_row.set_subtitle(f"{int(self.prefs.get('dock_size', 54))}px")
        dock_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 40, 68, 2)
        dock_scale.set_size_request(210, -1)
        dock_scale.set_valign(Gtk.Align.CENTER)
        dock_scale.set_value(int(self.prefs.get("dock_size", 54)))
        dock_scale.connect(
            "value-changed",
            lambda w: (
                dock_row.set_subtitle(f"{int(w.get_value())}px"),
                self._save_pref("dock_size", int(w.get_value())),
                self._rebuild_mini_desktop_preview(),
            ),
        )
        dock_row.add_suffix(dock_scale)
        vis_grp.add(dock_row)
        page.append(vis_grp)

        # Native Libadwaita KWin Effects Switch Group
        fx_grp = Adw.PreferencesGroup()
        fx_grp.set_title("Efeitos Visuais do KWin")
        for pk, title, desc, kw in (
            ("blur", "Blur Vidro Fosco", "Fundo translúcido suave nas janelas e painéis", ("kwinrc", "Plugins", "blurEnabled")),
            ("magiclamp", "Animação Magic Lamp", "Efeito fluido ao minimizar janelas para o dock", ("kwinrc", "Plugins", "magiclampEnabled")),
            ("scale", "Animação Scale / Glide", "Transição elástica ao abrir e fechar apps", ("kwinrc", "Plugins", "scaleEnabled")),
            ("overview", "Visão Geral (Overview)", "Exposição animada das janelas e workspaces", ("kwinrc", "Plugins", "overviewEnabled")),
            ("wobbly", "Janelas Elásticas (Wobbly)", "Efeito de gelatina ao arrastar janelas", ("kwinrc", "Plugins", "wobblywindowsEnabled")),
            ("topbar_perf", "Monitor na Barra Superior", "CPU, RAM e apps em 2º plano visíveis no topo", None),
        ):
            fx_grp.add(self._make_adw_switch_row(pk, title, desc, kw, refresh_preview=(pk == "topbar_perf")))
        page.append(fx_grp)

        return page

    def _apply_layout_preset(self, key: str, name: str) -> None:
        self._save_pref("layout_preset", key)
        if key == "minimal":
            self._save_pref("topbar_perf", False)
        elif key == "virtus":
            self._save_pref("topbar_perf", True)
        for k, b in self.layout_buttons.items():
            b.remove_css_class("zorin-layout-card-active")
            b.remove_css_class("zorin-layout-card")
            b.add_css_class("zorin-layout-card-active" if k == key else "zorin-layout-card")
        self._rebuild_mini_desktop_preview()
        self._show_toast(f"Layout '{name}' aplicado na prévia e salvo!")

    def _rebuild_mini_desktop_preview(self) -> None:
        if self.mini_preview_box is None:
            return
        while True:
            ch = self.mini_preview_box.get_first_child()
            if ch is None:
                break
            self.mini_preview_box.remove(ch)

        preset = str(self.prefs.get("layout_preset", "virtus"))

        if preset != "classic":
            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            top.add_css_class("mini-topbar")
            top.append(Gtk.Label(label="● ○ ○"))
            sp1 = Gtk.Box(); sp1.set_hexpand(True); top.append(sp1)
            top.append(Gtk.Label(label="Virtus OS • 11:25"))
            sp2 = Gtk.Box(); sp2.set_hexpand(True); top.append(sp2)
            top.append(Gtk.Label(label="CPU 18% • RAM 22% • Tray" if self.prefs.get("topbar_perf", True) else "Tray"))
            self.mini_preview_box.append(top)

        center = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        center.set_vexpand(True)
        center.set_halign(Gtk.Align.CENTER)
        center.set_valign(Gtk.Align.CENTER)
        center.set_margin_top(12)
        center.set_margin_bottom(10)

        win = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        win.add_css_class("mini-window")
        wbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        dots = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        dots.set_valign(Gtk.Align.CENTER)
        for cls in ("mini-dot-r", "mini-dot-y", "mini-dot-g"):
            d = Gtk.Box(); d.add_css_class(cls); dots.append(d)

        wtitle = Gtk.Label(label="Prévia Virtus OS")
        wtitle.add_css_class("virtus-card-desc")
        wtitle.set_hexpand(True)

        if self.prefs.get("traffic_side", "left") == "left":
            wbar.append(dots); wbar.append(wtitle)
        else:
            wbar.append(wtitle); wbar.append(dots)
        win.append(wbar)
        center.append(win)

        dock = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dock.add_css_class("mini-dock")
        dock.set_halign(Gtk.Align.FILL if preset == "classic" else Gtk.Align.CENTER)
        icon_sz = max(14, int(int(self.prefs.get("dock_size", 54)) / 2.8))
        for name in ("virtus-store", "virtus-hub", "luxmc"):
            dock.append(load_brand_logo(name, icon_sz))
        center.append(dock)
        self.mini_preview_box.append(center)

    def _make_adw_switch_row(
        self,
        pref_key: str,
        title: str,
        subtitle: str,
        kwin_tuple: tuple[str, str, str] | None,
        refresh_preview: bool = False,
    ) -> Adw.SwitchRow:
        row = Adw.SwitchRow()
        row.set_title(title)
        row.set_subtitle(subtitle)
        row.set_active(bool(self.prefs.get(pref_key, True)))
        row.connect(
            "notify::active",
            lambda r, _p: self._on_pref_toggled(pref_key, r.get_active(), title, kwin_tuple, refresh_preview),
        )
        return row

    def _on_pref_toggled(
        self,
        key: str,
        active: bool,
        title: str,
        kwin_tuple: tuple[str, str, str] | None,
        refresh_preview: bool,
    ) -> None:
        self._save_pref(key, active)
        if kwin_tuple is not None:
            self._kwrite(kwin_tuple[0], kwin_tuple[1], kwin_tuple[2], "true" if active else "false")
        if refresh_preview:
            self._rebuild_mini_desktop_preview()
        self._show_toast(f"{title}: {'ativado' if active else 'desativado'}")

    def _save_pref(self, key: str, value: object) -> None:
        self.prefs[key] = value
        _save_preferences(self.prefs)

    def _apply_accent(self, hex_col: str, name: str) -> None:
        self._save_pref("accent", hex_col)
        apply_accent_override(hex_col)
        for hx, btn in self.swatch_buttons.items():
            btn.remove_css_class("accent-swatch-active")
            if hx.lower() == hex_col.lower():
                btn.add_css_class("accent-swatch-active")
        self._show_toast(f"Cor '{name}' aplicada!")

    def _apply_traffic_side(self, side: str) -> None:
        self._save_pref("traffic_side", side)
        for s, b in self.side_buttons.items():
            b.remove_css_class("segmented-btn-active")
            b.remove_css_class("segmented-btn")
            b.add_css_class("segmented-btn-active" if s == side else "segmented-btn")
        if side == "left":
            self._kwrite("kwinrc", "org.kde.kdecoration2", "ButtonsOnLeft", "XIA")
            self._kwrite("kwinrc", "org.kde.kdecoration2", "ButtonsOnRight", "")
        else:
            self._kwrite("kwinrc", "org.kde.kdecoration2", "ButtonsOnLeft", "")
            self._kwrite("kwinrc", "org.kde.kdecoration2", "ButtonsOnRight", "IAX")
        self._rebuild_mini_desktop_preview()
        self._show_toast(f"Bolinhas movidas para a {'esquerda' if side == 'left' else 'direita'}!")

    def _kwrite(self, file_name: str, group: str, key: str, value: str) -> None:
        kwrite = shutil.which("kwriteconfig6")
        if not kwrite:
            return
        try:
            subprocess.run([kwrite, "--file", file_name, "--group", group, "--key", key, value], check=False, timeout=4)
            qdbus = shutil.which("qdbus6") or shutil.which("qdbus")
            if qdbus:
                subprocess.run([qdbus, "org.kde.KWin", "/KWin", "reconfigure"], check=False, timeout=4)
        except Exception:
            pass

    # ------------------------------------------------------------------ Page 6: Sistema & Áudio (Clean Adw Groups)
    def _build_system_page(self) -> Gtk.Widget:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=22)
        page.set_margin_top(24)
        page.set_margin_bottom(32)
        page.set_margin_start(28)
        page.set_margin_end(28)

        # 1. PipeWire Audio Group
        audio = get_audio_state()
        aud_grp = Adw.PreferencesGroup()
        aud_grp.set_title("Áudio PipeWire ao Vivo")
        aud_grp.set_description(audio.sink_name)

        out_row = Adw.ActionRow()
        out_row.set_title("Volume de Saída")
        out_row.set_subtitle(f"{audio.sink_vol_pct}%")
        out_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 120, 2)
        out_scale.set_size_request(220, -1)
        out_scale.set_valign(Gtk.Align.CENTER)
        out_scale.set_value(audio.sink_vol_pct)
        if not self.smoke_test:
            out_scale.connect("value-changed", lambda w: (out_row.set_subtitle(f"{int(w.get_value())}%"), set_sink_volume(int(w.get_value()))))
        out_mute = Gtk.Button(label="Mudo" if not audio.sink_muted else "Sem Som")
        out_mute.add_css_class("virtus-btn-danger-ghost" if audio.sink_muted else "virtus-btn-ghost")
        out_mute.set_valign(Gtk.Align.CENTER)
        out_mute.connect("clicked", lambda _b: (toggle_sink_mute(), self._show_toast("Saída de áudio alternada")))
        out_row.add_suffix(out_scale)
        out_row.add_suffix(out_mute)
        aud_grp.add(out_row)

        in_row = Adw.ActionRow()
        in_row.set_title("Microfone")
        in_row.set_subtitle(f"{audio.source_vol_pct}%")
        in_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 120, 2)
        in_scale.set_size_request(220, -1)
        in_scale.set_valign(Gtk.Align.CENTER)
        in_scale.set_value(audio.source_vol_pct)
        if not self.smoke_test:
            in_scale.connect("value-changed", lambda w: (in_row.set_subtitle(f"{int(w.get_value())}%"), set_source_volume(int(w.get_value()))))
        in_mute = Gtk.Button(label="Mutar Mic" if not audio.source_muted else "Mutado")
        in_mute.add_css_class("virtus-btn-danger-ghost" if audio.source_muted else "virtus-btn-ghost")
        in_mute.set_valign(Gtk.Align.CENTER)
        in_mute.connect("clicked", lambda _b: (toggle_source_mute(), self._show_toast("Microfone alternado")))
        in_row.add_suffix(in_scale)
        in_row.add_suffix(in_mute)
        aud_grp.add(in_row)
        page.append(aud_grp)

        # 2. Maintenance & Ping Group
        mnt_grp = Adw.PreferencesGroup()
        mnt_grp.set_title(GLib.markup_escape_text("Manutenção & Diagnóstico", -1))

        self.ping_row = Adw.ActionRow()
        self.ping_row.set_title("Teste de Ping Gamer (1.1.1.1)")
        self.ping_row.set_subtitle("Meça latência média e perda de pacotes em tempo real")
        ping_btn = Gtk.Button(label="Testar Ping")
        ping_btn.add_css_class("virtus-btn-primary")
        ping_btn.set_valign(Gtk.Align.CENTER)
        ping_btn.connect("clicked", lambda *_: self._run_ping())
        self.ping_row.add_suffix(ping_btn)
        mnt_grp.add(self.ping_row)

        upd_row = Adw.ActionRow()
        upd_row.set_title("Atualizar Aplicativos Flatpak")
        upd_row.set_subtitle("Atualiza jogos, launchers e runtimes em 1 clique")
        upd_btn = Gtk.Button(label="Atualizar")
        upd_btn.add_css_class("virtus-btn-ghost")
        upd_btn.set_valign(Gtk.Align.CENTER)
        upd_btn.connect("clicked", lambda *_: self._run_system_update())
        upd_row.add_suffix(upd_btn)
        mnt_grp.add(upd_row)

        stats = get_user_cache_stats()
        self.cache_row = Adw.ActionRow()
        self.cache_row.set_title("Limpeza Segura de Cache")
        self.cache_row.set_subtitle(f"Ocupado: {stats['total_mb']:.1f} MB (Loja + Miniaturas)")
        clr_btn = Gtk.Button(label="Limpar")
        clr_btn.add_css_class("virtus-btn-danger-ghost")
        clr_btn.set_valign(Gtk.Align.CENTER)
        clr_btn.connect("clicked", lambda *_: self._clean_cache())
        self.cache_row.add_suffix(clr_btn)
        mnt_grp.add(self.cache_row)

        rep_row = Adw.ActionRow()
        rep_row.set_title("Relatório Completo de Hardware")
        rep_row.set_subtitle(f"{self.static_hw.os_pretty_name} • Kernel {self.static_hw.kernel_release}")
        rep_btn = Gtk.Button(label="Copiar")
        rep_btn.add_css_class("virtus-btn-ghost")
        rep_btn.set_valign(Gtk.Align.CENTER)
        rep_btn.connect("clicked", lambda *_: self._copy_system_report())
        rep_row.add_suffix(rep_btn)
        mnt_grp.add(rep_row)

        page.append(mnt_grp)

        # 3. Monitores & Gamepads Group
        hw_grp = Adw.PreferencesGroup()
        hw_grp.set_title(GLib.markup_escape_text("Monitores, Bluetooth & Controles", -1))
        for disp in detect_displays():
            dr = Adw.ActionRow()
            dr.set_use_markup(False)
            dr.set_title(f"{disp.connector} {'(Principal)' if disp.primary else ''}")
            dr.set_subtitle(f"{disp.resolution} • {disp.refresh_hz}")
            hw_grp.add(dr)

        bt_row = Adw.ActionRow()
        bt_row.set_use_markup(False)
        bt_row.set_title("Bluetooth & Gamepads")
        pads = detect_gamepads()
        bt_row.set_subtitle(f"{get_bluetooth_status()} • " + (", ".join(pads) if pads else "Nenhum controle conectado no momento"))
        hw_grp.add(bt_row)
        page.append(hw_grp)

        # 4. Top Processes
        ph = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        t = Gtk.Label(label="Processos em 2º Plano", xalign=0)
        t.add_css_class("section-heading")
        t.set_hexpand(True)
        ph.append(t)

        sort_track = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        sort_track.add_css_class("segmented-track")
        for skey, slbl in (("cpu", "Por CPU"), ("ram", "Por RAM")):
            b = Gtk.Button(label=slbl)
            b.add_css_class("segmented-btn-active" if self.proc_sort_by == skey else "segmented-btn")
            b.connect("clicked", lambda *_, s=skey: self._set_proc_sort(s))
            self.proc_sort_btns[skey] = b
            sort_track.append(b)
        ph.append(sort_track)

        ref_btn = Gtk.Button(label="Atualizar")
        ref_btn.add_css_class("virtus-btn-ghost")
        ref_btn.connect("clicked", lambda *_: self._refresh_process_list())
        ph.append(ref_btn)
        page.append(ph)

        self.proc_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        page.append(self.proc_list_box)
        self._refresh_process_list()

        # 5. Autostart Adw Group
        autostart_entries = list_autostart_apps()
        if autostart_entries:
            as_grp = Adw.PreferencesGroup()
            as_grp.set_title("Inicialização Automática (~/.config/autostart)")
            for entry in autostart_entries:
                sr = Adw.SwitchRow()
                sr.set_title(entry.name)
                sr.set_subtitle(entry.exec_cmd or entry.path.name)
                sr.set_active(entry.enabled)
                sr.connect(
                    "notify::active",
                    lambda r, _p, p=entry.path, nm=entry.name: (
                        set_autostart_enabled(p, r.get_active()),
                        self._show_toast(f"Autostart '{nm}': {'ativado' if r.get_active() else 'desativado'}"),
                    ),
                )
                as_grp.add(sr)
            page.append(as_grp)

        return page

    def _run_ping(self) -> None:
        if self.ping_row:
            self.ping_row.set_subtitle("Testando ping em 1.1.1.1...")
        run_ping_test_async(
            "1.1.1.1",
            lambda msg, _ok: (
                self.ping_row.set_subtitle(msg) if self.ping_row else None,
                self._show_toast(msg),
            ),
        )

    def _run_system_update(self) -> None:
        self._show_toast("Verificando e atualizando aplicativos Flatpak...")
        run_flatpak_update_async(lambda _ok, msg: self._show_toast(msg))

    def _set_proc_sort(self, sort_by: str) -> None:
        self.proc_sort_by = sort_by
        for k, b in self.proc_sort_btns.items():
            b.remove_css_class("segmented-btn-active")
            b.remove_css_class("segmented-btn")
            b.add_css_class("segmented-btn-active" if k == sort_by else "segmented-btn")
        self._refresh_process_list()

    def _refresh_process_list(self) -> None:
        if self.proc_list_box is None:
            return
        while True:
            ch = self.proc_list_box.get_first_child()
            if ch is None:
                break
            self.proc_list_box.remove(ch)

        for proc in list_top_processes(limit=8, sort_by=self.proc_sort_by):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.add_css_class("virtus-card")
            name_lbl = Gtk.Label(label=proc.name, xalign=0)
            name_lbl.add_css_class("virtus-card-title")
            name_lbl.set_hexpand(True)

            pid_lbl = Gtk.Label(label=f"PID {proc.pid}")
            pid_lbl.add_css_class("virtus-tag")

            cpu_lbl = Gtk.Label(label=f"{proc.cpu_pct:.1f}% CPU")
            cpu_lbl.add_css_class("status-pill-warn" if proc.cpu_pct > 25.0 else "virtus-tag")

            ram_lbl = Gtk.Label(label=f"{proc.ram_mb:.0f} MB RAM")
            ram_lbl.add_css_class("virtus-tag")

            end_btn = Gtk.Button(label="Encerrar")
            end_btn.add_css_class("virtus-btn-danger-ghost")
            end_btn.connect(
                "clicked",
                lambda *_, p=proc.pid: (
                    self._show_toast(terminate_user_process(p)[1]),
                    self._refresh_process_list(),
                ),
            )

            row.append(name_lbl)
            row.append(pid_lbl)
            row.append(cpu_lbl)
            row.append(ram_lbl)
            row.append(end_btn)
            self.proc_list_box.append(row)

    def _clean_cache(self) -> None:
        freed = clear_safe_user_caches()
        if self.cache_row is not None:
            stats = get_user_cache_stats()
            self.cache_row.set_subtitle(f"Ocupado: {stats['total_mb']:.1f} MB (Loja + Miniaturas)")
        self._show_toast(f"Cache limpo! {freed:.1f} MB liberados.")

    def _copy_system_report(self) -> None:
        report = (
            f"OS: {self.static_hw.os_pretty_name}\n"
            f"Desktop: {self.static_hw.desktop_env} ({self.static_hw.session_type})\n"
            f"CPU: {self.static_hw.cpu_model} ({self.static_hw.cpu_cores} threads)\n"
            f"GPU: {self.static_hw.gpu_summary}\n"
            f"RAM: {self.static_hw.ram_total_gb} GB\n"
            f"Kernel: {self.static_hw.kernel_release}"
        )
        self._copy_text(report, "Relatório de hardware copiado!")

    def _copy_text(self, text: str, toast_msg: str) -> None:
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set(text)
            self._show_toast(toast_msg)

    def _spawn_cmd(self, cmd: tuple[str, ...], name: str) -> None:
        if not cmd:
            return
        try:
            subprocess.Popen(list(cmd), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            self._show_toast(f"Abrindo {name}...")
        except Exception as exc:
            self._show_toast(f"Erro ao abrir {name}: {exc}")

    def _launch_store(self) -> None:
        store_script = PROJECT_APPS_DIR / "virtus-store" / "virtus_store.py"
        if store_script.exists():
            subprocess.Popen(
                [sys.executable, str(store_script)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            self._show_toast("Abrindo Virtus Store...")
        elif shutil.which("virtus-store"):
            subprocess.Popen(["virtus-store"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            self._show_toast("Abrindo Virtus Store...")


class VirtusHubApp(Adw.Application):
    """GTK4/Adw Application wrapper for Virtus Hub."""

    def __init__(self, smoke_test: bool = False) -> None:
        super().__init__(application_id="com.virtusos.Hub")
        self.smoke_test = smoke_test
        self.connect("activate", self._on_activate)

    def _on_activate(self, _app: Adw.Application) -> None:
        configure_dark_adwaita()
        load_virtus_css()
        win = VirtusHubWindow(self, smoke_test=self.smoke_test)
        if self.smoke_test:
            GLib.idle_add(lambda: (win.close(), self.quit(), False)[-1])
        win.present()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Virtus Hub")
    parser.add_argument("--smoke-test", action="store_true", help="Run non-interactive startup check")
    args, remaining = parser.parse_known_args(argv)

    if args.smoke_test:
        hw = collect_static_hardware()
        assert hw.cpu_model
        load_virtus_css()

    app = VirtusHubApp(smoke_test=args.smoke_test)
    return app.run([sys.argv[0], *remaining])


if __name__ == "__main__":
    raise SystemExit(main())
