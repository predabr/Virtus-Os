#!/usr/bin/env python3
"""Virtus OS Installer — Flagship Illustrated 5-Step GTK4/Libadwaita OS Setup."""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
from zoneinfo import ZoneInfo

APP_ROOT = Path(__file__).resolve().parent
PROJECT_APPS_DIR = APP_ROOT.parent
if str(PROJECT_APPS_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_APPS_DIR))
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
from gi.repository import Adw, Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

from common.virtus_ui import (  # noqa: E402
    configure_dark_adwaita,
    create_virtus_headerbar,
    load_brand_logo,
    load_virtus_css,
    resolve_asset_path,
)
from disks import (  # noqa: E402
    DESKTOP_ENVIRONMENTS,
    INSTALL_SLIDES,
    KEYBOARDS,
    LANGUAGES,
    TIMEZONES,
    DesktopEnvOption,
    DiskInfo,
    HardwareSummary,
    NetworkStatus,
    detect_disks,
    detect_hardware_summary,
    detect_network_status,
    is_live_iso,
    read_live_mini_metrics,
)

# (key, title, sidebar_sub, icon_name, art_title, art_desc)
STEP_DEFS: tuple[tuple[str, str, str, str, str, str], ...] = (
    (
        "welcome",
        "Boas-Vindas",
        "Idioma & início",
        "go-home-symbolic",
        "Rápido. Minimalista. Gamer.",
        "Base Ubuntu 26.04 LTS com estética LordOS, Brave Browser e camada gamer de fábrica.",
    ),
    (
        "locale",
        "Teclado & Fuso",
        "Layout e hora local",
        "input-keyboard-symbolic",
        "Região & Digitação",
        "Valide seu layout ABNT2 e confirme o fuso horário sincronizado automaticamente.",
    ),
    (
        "desktop",
        "Ambiente Gráfico",
        "KDE, GNOME, Hyprland...",
        "preferences-desktop-wallpaper-symbolic",
        "Escolha sua Interface",
        "Use o KDE Plasma 6 estilo LordOS já incluso na ISO ou instale GNOME, Hyprland, XFCE ou LXQt automaticamente.",
    ),
    (
        "disk",
        "Disco de Destino",
        "SSD/HD e formato",
        "drive-harddisk-symbolic",
        "Armazenamento Limpo",
        "Particionamento GPT automático com EFI, sistema otimizado e swap comprimida ZRAM.",
    ),
    (
        "user",
        "Sua Conta",
        "Perfil e acesso",
        "avatar-default-symbolic",
        "Sua Identidade",
        "Crie seu usuário local e escolha entrar direto na área de trabalho ao ligar o PC.",
    ),
    (
        "summary",
        "Confirmar",
        "Revisar e instalar",
        "emblem-ok-symbolic",
        "Pronto para Começar",
        "Revise suas escolhas finais. Em poucos minutos seu Virtus OS estará pronto.",
    ),
)

STEP_ORDER: tuple[str, ...] = tuple(s[0] for s in STEP_DEFS)

LANG_FLAGS: tuple[str, ...] = ("BR", "US", "ES")

PROGRESS_MILESTONES: tuple[str, ...] = (
    "Criando tabela GPT e partições (EFI + Sistema)",
    "Copiando Virtus OS para o disco",
    "Configurando idioma, fuso horário e teclado",
    "Aplicando ambiente gráfico e preferências de login",
    "Criando usuário e configurando acesso",
    "Instalando bootloader GRUB UEFI (Secure Boot)",
)


class VirtusInstallerWindow(Adw.ApplicationWindow):
    """Zorin/Ubuntu-inspired Illustrated 5-Step OS Installer."""

    def __init__(
        self,
        app: Adw.Application,
        smoke_test: bool = False,
        real_install: bool = False,
    ) -> None:
        super().__init__(application=app)
        self.set_title("Instalar Virtus OS")
        self.set_default_size(1020, 650)
        self.set_size_request(860, 580)
        self.add_css_class("virtus-window")

        self.smoke_test = smoke_test
        self.live_iso = is_live_iso()
        self.real_install_mode = bool(real_install and self.live_iso)

        self.hw: HardwareSummary = detect_hardware_summary()
        self.disks: list[DiskInfo] = detect_disks()
        self.selected_disk: DiskInfo = self.disks[0]
        self.net_status: NetworkStatus = detect_network_status()

        # Setup choices
        self.lang_idx = 0
        self.kb_idx = 0
        self.tz_idx = 0
        self.selected_de: DesktopEnvOption = DESKTOP_ENVIRONMENTS[0]
        self.fs_type = "ext4"
        self.full_name = "Jogador Virtus"
        self.username = "virtus"
        self.hostname = "virtus-pc"
        self.password = "virtus"
        self.password_confirm = "virtus"
        self.autologin = True

        self.current_step_idx = 0
        self.max_reached_idx = 0
        self._slide_idx = 0
        self._slide_timer_id: int | None = None
        self._demo_timer_id: int | None = None
        self._clock_timer_id: int | None = None
        self._preview_timer_id: int | None = None
        self._in_live_preview = False

        # Dynamic widget references
        self.stage_icon: Gtk.Image | None = None
        self.stage_title: Gtk.Label | None = None
        self.stage_desc: Gtk.Label | None = None
        self.stepper_btns: list[Gtk.Button] = []
        self.step_circles: list[Gtk.Label] = []
        self.lang_cards: list[Gtk.Button] = []
        self.de_cards: dict[str, Gtk.Button] = {}

        self.footer_bar: Gtk.Box | None = None
        self.footer_back_btn: Gtk.Button | None = None
        self.footer_sec_btn: Gtk.Button | None = None
        self.footer_next_btn: Gtk.Button | None = None

        self.kb_feedback_lbl: Gtk.Label | None = None
        self.tz_clock_lbl: Gtk.Label | None = None

        self.disk_cards: dict[str, Gtk.Button] = {}
        self.fs_buttons: dict[str, Gtk.Button] = {}
        self.part_bar_title: Gtk.Label | None = None

        self.user_avatar_lbl: Gtk.Label | None = None
        self.user_preview_lbl: Gtk.Label | None = None
        self.user_host_lbl: Gtk.Label | None = None
        self.pw_bar_fill: Gtk.Box | None = None
        self.pw_status_lbl: Gtk.Label | None = None

        self.summary_grp_host: Gtk.Box | None = None
        self.summary_notice: Adw.Banner | None = None
        self.progress_bar: Gtk.ProgressBar | None = None
        self.progress_pct_lbl: Gtk.Label | None = None
        self.progress_status_lbl: Gtk.Label | None = None
        self.slide_box: Gtk.Box | None = None
        self.milestone_labels: list[Gtk.Label] = []
        self.log_buffer: Gtk.TextBuffer | None = None
        self.done_summary_lbl: Gtk.Label | None = None

        # Live preview refs
        self.live_clock_lbl: Gtk.Label | None = None
        self.live_cpu_chip: Gtk.Label | None = None
        self.live_ram_chip: Gtk.Label | None = None
        self.live_wallpaper_pic: Gtk.Picture | None = None

        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.toast_overlay.set_child(outer)

        title_lbl = Gtk.Label(label="Instalador do Virtus OS")
        title_lbl.add_css_class("toolbar-title")
        mode_pill = Gtk.Label(label="Live ISO" if self.real_install_mode else "Modo Demonstração")
        mode_pill.add_css_class("status-pill-ok" if self.real_install_mode else "virtus-tag")

        outer.append(create_virtus_headerbar(self, title_widget=title_lbl, end_widget=mode_pill))

        self.root_stack = Gtk.Stack()
        self.root_stack.set_hexpand(True)
        self.root_stack.set_vexpand(True)
        self.root_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.root_stack.set_transition_duration(180)

        self.root_stack.add_named(self._build_wizard_shell(), "wizard")
        self.root_stack.add_named(self._build_live_preview_shell(), "live_preview")
        outer.append(self.root_stack)

        if smoke_test:
            self.root_stack.set_visible_child_name("live_preview")
            self.root_stack.set_visible_child_name("wizard")
            for idx in range(len(STEP_ORDER)):
                self._go_step(idx)
            self._rebuild_summary()
            self.wizard_stack.set_visible_child_name("progress")
            self.wizard_stack.set_visible_child_name("done")
            self._go_step(0)
        else:
            self.connect("close-request", self._on_close)
            self._clock_timer_id = GLib.timeout_add(1000, self._tick_clocks)

    def _on_close(self, *_args: object) -> bool:
        for attr in ("_slide_timer_id", "_demo_timer_id", "_clock_timer_id", "_preview_timer_id"):
            tid = getattr(self, attr)
            if tid is not None:
                GLib.source_remove(tid)
                setattr(self, attr, None)
        return False

    def _show_toast(self, text: str) -> None:
        toast = Adw.Toast.new(text)
        toast.set_timeout(4)
        self.toast_overlay.add_toast(toast)

    # ================================================================== Split Shell (Illustrated Art Panel + Content)
    def _build_wizard_shell(self) -> Gtk.Widget:
        shell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        shell.set_hexpand(True)
        shell.set_vexpand(True)

        shell.append(self._build_illustrated_sidebar())

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        right.set_hexpand(True)
        right.set_vexpand(True)

        self.wizard_stack = Gtk.Stack()
        self.wizard_stack.set_hexpand(True)
        self.wizard_stack.set_vexpand(True)
        self.wizard_stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.wizard_stack.set_transition_duration(180)

        self.wizard_stack.add_named(self._wrap_page(self._build_welcome_step()), "welcome")
        self.wizard_stack.add_named(self._wrap_page(self._build_locale_step()), "locale")
        self.wizard_stack.add_named(self._wrap_page(self._build_desktop_step()), "desktop")
        self.wizard_stack.add_named(self._wrap_page(self._build_disk_step()), "disk")
        self.wizard_stack.add_named(self._wrap_page(self._build_user_step()), "user")
        self.wizard_stack.add_named(self._wrap_page(self._build_summary_step()), "summary")
        self.wizard_stack.add_named(self._wrap_page(self._build_progress_step()), "progress")
        self.wizard_stack.add_named(self._wrap_page(self._build_done_step()), "done")

        right.append(self.wizard_stack)
        right.append(self._build_footer_bar())
        shell.append(right)

        self._sync_footer()
        return shell

    def _wrap_page(self, child: Gtk.Widget) -> Gtk.ScrolledWindow:
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_vexpand(True)
        clamp = Adw.Clamp()
        clamp.set_maximum_size(640)
        clamp.set_tightening_threshold(520)
        clamp.set_child(child)
        sw.set_child(clamp)
        return sw

    def _build_illustrated_sidebar(self) -> Gtk.Widget:
        art = Gtk.Overlay()
        art.add_css_class("installer-art-panel")
        art.set_size_request(300, -1)
        art.set_overflow(Gtk.Overflow.HIDDEN)

        wall = Gtk.Picture()
        wall.set_can_shrink(True)
        wall.set_content_fit(Gtk.ContentFit.COVER)
        wpath = resolve_asset_path("virtus-wallpaper.png")
        if wpath is not None:
            wall.set_filename(str(wpath))
        art.set_child(wall)

        scrim = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        scrim.add_css_class("installer-art-scrim")
        scrim.set_vexpand(True)

        # Brand Header
        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        brand.append(load_brand_logo("virtus-os", 46))
        btxt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        btxt.set_valign(Gtk.Align.CENTER)
        bn = Gtk.Label(label="Virtus OS", xalign=0)
        bn.add_css_class("virtus-card-title")
        bv = Gtk.Label(label="0.1.0 LTS • RESOLUTE", xalign=0)
        bv.add_css_class("installer-brand-sub")
        btxt.append(bn)
        btxt.append(bv)
        brand.append(btxt)
        scrim.append(brand)

        # Contextual Step Artwork Card
        stage_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        stage_card.add_css_class("installer-stage-glass")

        badge = Gtk.Box()
        badge.add_css_class("pika-icon-badge")
        badge.set_halign(Gtk.Align.START)
        self.stage_icon = Gtk.Image.new_from_icon_name(STEP_DEFS[0][3])
        self.stage_icon.set_pixel_size(20)
        self.stage_icon.set_hexpand(True)
        self.stage_icon.set_vexpand(True)
        badge.append(self.stage_icon)

        self.stage_title = Gtk.Label(label=STEP_DEFS[0][4], xalign=0)
        self.stage_title.add_css_class("virtus-card-title")
        self.stage_desc = Gtk.Label(label=STEP_DEFS[0][5], xalign=0)
        self.stage_desc.add_css_class("virtus-card-desc")
        self.stage_desc.set_wrap(True)

        stage_card.append(badge)
        stage_card.append(self.stage_title)
        stage_card.append(self.stage_desc)
        scrim.append(stage_card)

        # Vertical 5-Step Stepper
        steps_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        steps_box.set_vexpand(True)
        for idx, (_k, stitle, ssub, _ico, _at, _ad) in enumerate(STEP_DEFS):
            btn = Gtk.Button()
            btn.add_css_class("stepper-btn-active" if idx == 0 else "stepper-btn")
            btn.connect("clicked", lambda *_, i=idx: self._on_stepper_clicked(i))

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            circle = Gtk.Label(label=str(idx + 1))
            circle.add_css_class("step-circle-active" if idx == 0 else "step-circle")
            circle.set_halign(Gtk.Align.CENTER)
            circle.set_valign(Gtk.Align.CENTER)

            labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            tl = Gtk.Label(label=stitle, xalign=0); tl.add_css_class("step-title")
            sl = Gtk.Label(label=ssub, xalign=0); sl.add_css_class("step-subtitle")
            labels.append(tl); labels.append(sl)

            row.append(circle); row.append(labels)
            btn.set_child(row)
            self.stepper_btns.append(btn)
            self.step_circles.append(circle)
            steps_box.append(btn)
        scrim.append(steps_box)

        # Hardware Pill at Bottom
        hw_line = Gtk.Label(
            label=f"{self.hw.cpu}  •  {self.hw.ram_gb} GB RAM",
            xalign=0,
        )
        hw_line.add_css_class("installer-hw-box")
        hw_line.set_ellipsize(3)
        scrim.append(hw_line)

        art.add_overlay(scrim)
        return art

    def _build_footer_bar(self) -> Gtk.Box:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bar.add_css_class("installer-footer-bar")

        back_btn = Gtk.Button(label="← Voltar")
        back_btn.add_css_class("virtus-btn-ghost")
        back_btn.connect("clicked", lambda *_: self._go_step(self.current_step_idx - 1))

        sec_btn = Gtk.Button(label="Testar Virtus OS")
        sec_btn.add_css_class("virtus-btn-ghost")
        sec_btn.connect("clicked", lambda *_: self._on_footer_secondary())

        sp = Gtk.Box(); sp.set_hexpand(True)

        next_btn = Gtk.Button(label="Começar Instalação →")
        next_btn.add_css_class("virtus-btn-primary")
        next_btn.connect("clicked", lambda *_: self._on_footer_next())

        bar.append(back_btn); bar.append(sec_btn); bar.append(sp); bar.append(next_btn)
        self.footer_bar = bar
        self.footer_back_btn = back_btn
        self.footer_sec_btn = sec_btn
        self.footer_next_btn = next_btn
        return bar

    def _on_stepper_clicked(self, idx: int) -> None:
        vis = self.wizard_stack.get_visible_child_name()
        if vis in ("progress", "done"):
            return
        if idx <= self.max_reached_idx or idx <= self.current_step_idx + 1:
            self._go_step(idx)

    def _go_step(self, idx: int) -> None:
        self.current_step_idx = max(0, min(len(STEP_ORDER) - 1, idx))
        self.max_reached_idx = max(self.max_reached_idx, self.current_step_idx)
        name, _t, _s, ico, art_t, art_d = STEP_DEFS[self.current_step_idx]
        if name == "summary":
            self._rebuild_summary()
        self.wizard_stack.set_visible_child_name(name)
        if self.stage_icon:
            self.stage_icon.set_from_icon_name(ico)
        if self.stage_title:
            self.stage_title.set_text(art_t)
        if self.stage_desc:
            self.stage_desc.set_text(art_d)
        self._update_stepper_visuals(all_done=False)
        self._sync_footer()

    def _update_stepper_visuals(self, all_done: bool = False) -> None:
        for i, (btn, circle) in enumerate(zip(self.stepper_btns, self.step_circles)):
            for cls in ("stepper-btn", "stepper-btn-active", "stepper-btn-done"):
                btn.remove_css_class(cls)
            for cls in ("step-circle", "step-circle-active", "step-circle-done"):
                circle.remove_css_class(cls)
            if all_done or i < self.current_step_idx:
                btn.add_css_class("stepper-btn-done")
                circle.add_css_class("step-circle-done")
                circle.set_text("✓")
            elif i == self.current_step_idx:
                btn.add_css_class("stepper-btn-active")
                circle.add_css_class("step-circle-active")
                circle.set_text(str(i + 1))
            else:
                btn.add_css_class("stepper-btn")
                circle.add_css_class("step-circle")
                circle.set_text(str(i + 1))

    def _sync_footer(self) -> None:
        if not (self.footer_bar and self.footer_back_btn and self.footer_sec_btn and self.footer_next_btn):
            return
        vis = self.wizard_stack.get_visible_child_name()
        if vis in ("progress", "done"):
            self.footer_bar.set_visible(False)
            return

        self.footer_bar.set_visible(True)
        step = STEP_ORDER[self.current_step_idx]
        self.footer_back_btn.set_visible(self.current_step_idx > 0)

        if step == "welcome":
            self.footer_sec_btn.set_visible(True)
            self.footer_sec_btn.set_label(
                "Experimentar Live Desktop" if self.real_install_mode else "Testar Virtus OS"
            )
            self.footer_next_btn.set_label("Começar Instalação →")
        elif step == "disk":
            self.footer_sec_btn.set_visible(True)
            self.footer_sec_btn.set_label("Abrir GParted")
            self.footer_next_btn.set_label("Continuar →")
        elif step == "summary":
            self.footer_sec_btn.set_visible(False)
            self.footer_next_btn.set_label("Instalar Virtus OS")
        else:
            self.footer_sec_btn.set_visible(False)
            self.footer_next_btn.set_label("Continuar →")

    def _on_footer_secondary(self) -> None:
        step = STEP_ORDER[self.current_step_idx]
        if step == "welcome":
            self._enter_try_virtus()
        elif step == "disk":
            self._open_gparted()

    def _on_footer_next(self) -> None:
        step = STEP_ORDER[self.current_step_idx]
        if step == "user":
            if not self.password or self.password != self.password_confirm:
                self._show_toast("Verifique a senha e a confirmação antes de continuar.")
                return
        if step == "summary":
            self._start_installation()
            return
        self._go_step(self.current_step_idx + 1)

    def _enter_try_virtus(self) -> None:
        if self.real_install_mode:
            self.close()
            return
        self._in_live_preview = True
        self.root_stack.set_visible_child_name("live_preview")
        if not self.smoke_test and self._preview_timer_id is None:
            self._update_live_preview_metrics()
            self._preview_timer_id = GLib.timeout_add(1800, self._update_live_preview_metrics)

    def _exit_live_preview(self, target_step: int | None = None) -> None:
        self._in_live_preview = False
        if self._preview_timer_id is not None:
            GLib.source_remove(self._preview_timer_id)
            self._preview_timer_id = None
        self.root_stack.set_visible_child_name("wizard")
        if target_step is not None:
            self._go_step(target_step)

    # ================================================================== Step 1: Welcome & Visual Language Cards
    def _build_welcome_step(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        box.set_margin_top(34)
        box.set_margin_bottom(28)
        box.set_margin_start(30)
        box.set_margin_end(30)

        t = Gtk.Label(label="Escolha o seu idioma", xalign=0)
        t.add_css_class("installer-hero-title")
        s = Gtk.Label(
            label="Selecione o idioma principal do sistema antes de avançar para a instalação.",
            xalign=0,
        )
        s.add_css_class("installer-hero-sub")
        s.set_wrap(True)
        box.append(t)
        box.append(s)

        # Clean Zorin/Ubuntu Flutter Language Cards
        lbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for idx, (_code, label) in enumerate(LANGUAGES):
            btn = Gtk.Button()
            btn.add_css_class("lang-card-active" if idx == self.lang_idx else "lang-card")
            btn.connect("clicked", lambda *_, i=idx: self._select_language(i))

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
            flag = Gtk.Label(label=LANG_FLAGS[idx])
            flag.add_css_class("virtus-tag")
            flag.set_valign(Gtk.Align.CENTER)
            lbl = Gtk.Label(label=label, xalign=0)
            lbl.add_css_class("virtus-card-title")
            lbl.set_hexpand(True)
            lbl.set_valign(Gtk.Align.CENTER)
            row.append(flag)
            row.append(lbl)
            btn.set_child(row)
            self.lang_cards.append(btn)
            lbox.append(btn)
        box.append(lbox)

        # Readiness Pills Strip
        pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for ptxt, pcls in (
            ("UEFI" if self.hw.is_uefi else "BIOS", "readiness-pill"),
            ("Internet OK" if self.net_status.connected else "Modo Offline", "readiness-pill" if self.net_status.connected else "virtus-tag"),
            ("Vulkan Pronto", "readiness-pill-info"),
            ("Zero Snap • Secure Boot", "readiness-pill-info"),
        ):
            pl = Gtk.Label(label=ptxt)
            pl.add_css_class(pcls)
            pills.append(pl)
        box.append(pills)
        return box

    def _select_language(self, idx: int) -> None:
        self.lang_idx = idx
        for i, btn in enumerate(self.lang_cards):
            btn.remove_css_class("lang-card-active")
            btn.remove_css_class("lang-card")
            btn.add_css_class("lang-card-active" if i == idx else "lang-card")

    # ================================================================== Step 2: Keyboard & Timezone
    def _build_locale_step(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.set_margin_top(30)
        box.set_margin_bottom(28)
        box.set_margin_start(30)
        box.set_margin_end(30)

        t = Gtk.Label(label="Teclado e Fuso Horário", xalign=0)
        t.add_css_class("detail-title")
        box.append(t)

        grp = Adw.PreferencesGroup()
        grp.set_title(GLib.markup_escape_text("Configuração Regional", -1))

        kb_row = Adw.ComboRow()
        kb_row.set_use_markup(False)
        kb_row.set_title("Layout do Teclado")
        kb_row.set_model(Gtk.StringList.new([lbl for _c, lbl, _b in KEYBOARDS]))
        kb_row.set_selected(self.kb_idx)
        kb_row.connect("notify::selected", lambda r, _p: setattr(self, "kb_idx", int(r.get_selected())))
        grp.add(kb_row)

        test_row = Adw.EntryRow()
        test_row.set_title("Teste aqui ç, acentos e teclas...")
        test_row.connect("changed", self._on_kb_typed)
        grp.add(test_row)

        tz_row = Adw.ComboRow()
        tz_row.set_use_markup(False)
        tz_row.set_title("Fuso Horário")
        tz_row.set_model(Gtk.StringList.new(list(TIMEZONES)))
        tz_row.set_selected(self.tz_idx)
        tz_row.connect("notify::selected", self._on_tz_changed)
        grp.add(tz_row)
        box.append(grp)

        info_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        info_row.add_css_class("virtus-card")
        self.kb_feedback_lbl = Gtk.Label(label="Layout ABNT2 pronto", xalign=0)
        self.kb_feedback_lbl.add_css_class("virtus-card-desc")
        self.kb_feedback_lbl.set_hexpand(True)
        self.tz_clock_lbl = Gtk.Label(label=self._format_tz_clock(), xalign=1)
        self.tz_clock_lbl.add_css_class("virtus-tag")
        info_row.append(self.kb_feedback_lbl)
        info_row.append(self.tz_clock_lbl)
        box.append(info_row)
        return box

    def _on_kb_typed(self, row: Adw.EntryRow) -> None:
        if self.kb_feedback_lbl is None:
            return
        txt = row.get_text()
        if not txt:
            self.kb_feedback_lbl.set_text("Layout ABNT2 pronto")
        else:
            self.kb_feedback_lbl.set_text("Acentuação OK ✓" if any(ord(c) > 127 for c in txt) else f"Entrada OK ({len(txt)} chars)")

    def _on_tz_changed(self, row: Adw.ComboRow, _p: object) -> None:
        self.tz_idx = int(row.get_selected())
        if self.tz_clock_lbl:
            self.tz_clock_lbl.set_text(self._format_tz_clock())

    def _format_tz_clock(self) -> str:
        try:
            return datetime.now(ZoneInfo(TIMEZONES[self.tz_idx])).strftime("%H:%M • %d/%m/%Y")
        except Exception:
            return datetime.now().strftime("%H:%M • %d/%m/%Y")

    def _tick_clocks(self) -> bool:
        if self.tz_clock_lbl and not self._in_live_preview:
            self.tz_clock_lbl.set_text(self._format_tz_clock())
        if self.live_clock_lbl and self._in_live_preview:
            self.live_clock_lbl.set_text(datetime.now().strftime("%d de %b  %H:%M"))
        return True

    # ================================================================== Step 3: Desktop Environment
    def _build_desktop_step(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_margin_top(28)
        box.set_margin_bottom(28)
        box.set_margin_start(30)
        box.set_margin_end(30)

        t = Gtk.Label(label="Escolha o Ambiente Gráfico", xalign=0)
        t.add_css_class("detail-title")
        s = Gtk.Label(
            label="O KDE Plasma 6 estilo LordOS funciona offline na hora. Os demais ambientes (GNOME, Hyprland, XFCE e LXQt) são baixados durante a instalação quando há internet.",
            xalign=0,
        )
        s.add_css_class("installer-hero-sub")
        s.set_wrap(True)
        box.append(t)
        box.append(s)

        de_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for de in DESKTOP_ENVIRONMENTS:
            btn = Gtk.Button()
            btn.add_css_class("zorin-layout-card-active" if de.key == self.selected_de.key else "zorin-layout-card")
            btn.connect("clicked", lambda *_, opt=de: self._select_desktop_env(opt))

            vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)

            ic = Gtk.Image.new_from_icon_name(de.icon_name)
            ic.set_pixel_size(24)
            ic.set_valign(Gtk.Align.CENTER)

            title_lbl = Gtk.Label(label=de.title, xalign=0)
            title_lbl.add_css_class("virtus-card-title")
            title_lbl.set_hexpand(True)
            title_lbl.set_valign(Gtk.Align.CENTER)

            badge_lbl = Gtk.Label(label=de.badge)
            badge_lbl.add_css_class("status-pill-ok" if de.key == "kde" else "virtus-tag")
            badge_lbl.set_valign(Gtk.Align.CENTER)

            ram_lbl = Gtk.Label(label=de.ram_label)
            ram_lbl.add_css_class("virtus-tag")
            ram_lbl.set_valign(Gtk.Align.CENTER)

            top.append(ic)
            top.append(title_lbl)
            top.append(badge_lbl)
            top.append(ram_lbl)

            desc_lbl = Gtk.Label(label=de.description, xalign=0)
            desc_lbl.add_css_class("virtus-card-desc")
            desc_lbl.set_wrap(True)

            vbox.append(top)
            vbox.append(desc_lbl)
            btn.set_child(vbox)
            self.de_cards[de.key] = btn
            de_box.append(btn)

        box.append(de_box)
        return box

    def _select_desktop_env(self, de: DesktopEnvOption) -> None:
        self.selected_de = de
        for key, btn in self.de_cards.items():
            btn.remove_css_class("zorin-layout-card-active")
            btn.remove_css_class("zorin-layout-card")
            btn.add_css_class("zorin-layout-card-active" if key == de.key else "zorin-layout-card")

    # ================================================================== Step 4: Disk
    def _build_disk_step(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.set_margin_top(30)
        box.set_margin_bottom(28)
        box.set_margin_start(30)
        box.set_margin_end(30)

        t = Gtk.Label(label="Onde instalar o Virtus OS?", xalign=0)
        t.add_css_class("detail-title")
        box.append(t)

        dbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for disk in self.disks:
            btn = Gtk.Button()
            btn.add_css_class("zorin-layout-card-active" if disk.device == self.selected_disk.device else "zorin-layout-card")
            btn.connect("clicked", lambda *_, d=disk: self._select_disk(d))

            vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            ic = Gtk.Image.new_from_icon_name("drive-harddisk-symbolic")
            ic.set_pixel_size(26)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            info.set_hexpand(True)
            tl = Gtk.Label(label=f"{disk.model} ({disk.device})", xalign=0)
            tl.add_css_class("virtus-card-title")
            sl = Gtk.Label(
                label=f"{disk.size_gb} GB • {disk.transport}" + (" • Removível" if disk.removable else " • Interno"),
                xalign=0,
            )
            sl.add_css_class("virtus-card-desc")
            info.append(tl)
            info.append(sl)
            pill = Gtk.Label(label=f"{disk.size_gb} GB")
            pill.add_css_class("virtus-tag")
            pill.set_valign(Gtk.Align.CENTER)
            row.append(ic)
            row.append(info)
            row.append(pill)
            vbox.append(row)

            if disk.partitions:
                chips = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                for p in disk.partitions[:4]:
                    cl = Gtk.Label(label=f"{p.name.replace('/dev/', '')}: {p.fstype} ({p.size_gb} GB)")
                    cl.add_css_class("partition-chip")
                    chips.append(cl)
                vbox.append(chips)

            btn.set_child(vbox)
            self.disk_cards[disk.device] = btn
            dbox.append(btn)
        box.append(dbox)

        bar_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        bar_card.add_css_class("virtus-card")

        top_fs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.part_bar_title = Gtk.Label(
            label=f"Layout em {self.selected_disk.device} ({self.selected_disk.size_gb} GB)",
            xalign=0,
        )
        self.part_bar_title.add_css_class("virtus-card-title")
        self.part_bar_title.set_hexpand(True)
        top_fs.append(self.part_bar_title)

        fs_track = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        fs_track.add_css_class("segmented-track")
        for fkey, flbl in (("ext4", "ext4 (Padrão)"), ("btrfs", "Btrfs")):
            b = Gtk.Button(label=flbl)
            b.add_css_class("segmented-btn-active" if self.fs_type == fkey else "segmented-btn")
            b.connect("clicked", lambda *_, fk=fkey: self._select_fs(fk))
            self.fs_buttons[fkey] = b
            fs_track.append(b)
        top_fs.append(fs_track)
        bar_card.append(top_fs)

        wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        wrap.add_css_class("partition-bar-wrap")
        efi = Gtk.Box(); efi.add_css_class("partition-bar-efi"); efi.set_size_request(52, -1)
        root = Gtk.Box(); root.add_css_class("partition-bar-root"); root.set_hexpand(True)
        zram = Gtk.Box(); zram.add_css_class("partition-bar-zram"); zram.set_size_request(62, -1)
        wrap.append(efi); wrap.append(root); wrap.append(zram)
        bar_card.append(wrap)

        leg = Gtk.Label(label="■ EFI 512 MB (FAT32)   ■ Virtus OS (Sistema)   ■ ZRAM (RAM Comprimida)", xalign=0)
        leg.add_css_class("virtus-card-desc")
        bar_card.append(leg)
        box.append(bar_card)
        return box

    def _select_disk(self, disk: DiskInfo) -> None:
        self.selected_disk = disk
        for dev, btn in self.disk_cards.items():
            btn.remove_css_class("zorin-layout-card-active")
            btn.remove_css_class("zorin-layout-card")
            btn.add_css_class("zorin-layout-card-active" if dev == disk.device else "zorin-layout-card")
        if self.part_bar_title:
            self.part_bar_title.set_text(f"Layout em {disk.device} ({disk.size_gb} GB)")

    def _select_fs(self, fs: str) -> None:
        self.fs_type = fs
        for fk, b in self.fs_buttons.items():
            b.remove_css_class("segmented-btn-active")
            b.remove_css_class("segmented-btn")
            b.add_css_class("segmented-btn-active" if fk == fs else "segmented-btn")

    def _open_gparted(self) -> None:
        if shutil.which("gparted"):
            subprocess.Popen(["gparted"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        else:
            self._show_toast("GParted disponível apenas na Live ISO.")

    # ================================================================== Step 4: User
    def _build_user_step(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_margin_top(26)
        box.set_margin_bottom(26)
        box.set_margin_start(30)
        box.set_margin_end(30)

        t = Gtk.Label(label="Criar Conta do Usuário", xalign=0)
        t.add_css_class("detail-title")
        box.append(t)

        # Live Initials Identity Badge
        id_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        id_card.add_css_class("virtus-card")
        av_btn = Gtk.Button()
        av_btn.add_css_class("avatar-pick-btn-active")
        av_btn.set_can_focus(False)
        self.user_avatar_lbl = Gtk.Label(label="J")
        av_btn.set_child(self.user_avatar_lbl)
        av_info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        av_info.set_valign(Gtk.Align.CENTER)
        self.user_preview_lbl = Gtk.Label(label=self.full_name, xalign=0)
        self.user_preview_lbl.add_css_class("virtus-card-title")
        self.user_host_lbl = Gtk.Label(label=f"{self.username}@{self.hostname}", xalign=0)
        self.user_host_lbl.add_css_class("virtus-card-desc")
        av_info.append(self.user_preview_lbl)
        av_info.append(self.user_host_lbl)
        id_card.append(av_btn)
        id_card.append(av_info)
        box.append(id_card)

        grp = Adw.PreferencesGroup()
        grp.set_title(GLib.markup_escape_text("Acesso ao Sistema", -1))

        name_row = Adw.EntryRow(); name_row.set_title("Seu Nome"); name_row.set_text(self.full_name)
        user_row = Adw.EntryRow(); user_row.set_title("Usuário (login)"); user_row.set_text(self.username)
        host_row = Adw.EntryRow(); host_row.set_title("Nome do Computador"); host_row.set_text(self.hostname)

        def sync_id() -> None:
            if self.user_avatar_lbl:
                self.user_avatar_lbl.set_text((self.full_name[:1] or "V").upper())
            if self.user_preview_lbl:
                self.user_preview_lbl.set_text(self.full_name)
            if self.user_host_lbl:
                self.user_host_lbl.set_text(f"{self.username}@{self.hostname}")

        def on_name_changed(r: Adw.EntryRow) -> None:
            self.full_name = r.get_text().strip() or "Jogador Virtus"
            slug = re.sub(r"[^a-z0-9_-]", "", self.full_name.lower().split()[0]) or "virtus"
            user_row.set_text(slug)
            sync_id()

        name_row.connect("changed", on_name_changed)
        user_row.connect("changed", lambda r: (setattr(self, "username", re.sub(r"[^a-z0-9_-]", "", r.get_text().lower()) or "virtus"), sync_id()))
        host_row.connect("changed", lambda r: (setattr(self, "hostname", re.sub(r"[^a-z0-9-]", "", r.get_text().lower()) or "virtus-pc"), sync_id()))

        pw_row = Adw.PasswordEntryRow(); pw_row.set_title("Senha"); pw_row.set_text(self.password)
        pw2_row = Adw.PasswordEntryRow(); pw2_row.set_title("Confirmar Senha"); pw2_row.set_text(self.password_confirm)

        auto_row = Adw.SwitchRow()
        auto_row.set_use_markup(False)
        auto_row.set_title("Entrar automaticamente ao ligar o PC")
        auto_row.set_subtitle("Abre direto na área de trabalho")
        auto_row.set_active(self.autologin)
        auto_row.connect("notify::active", lambda r, _p: setattr(self, "autologin", r.get_active()))

        for r in (name_row, user_row, host_row, pw_row, pw2_row, auto_row):
            grp.add(r)
        box.append(grp)

        pw_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        pw_card.add_css_class("virtus-card")
        pw_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        pt = Gtk.Label(label="Força da Senha", xalign=0); pt.add_css_class("virtus-card-title"); pt.set_hexpand(True)
        self.pw_status_lbl = Gtk.Label(label="Senhas coincidem ✓", xalign=1); self.pw_status_lbl.add_css_class("virtus-card-desc")
        pw_top.append(pt); pw_top.append(self.pw_status_lbl)

        pw_track = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        pw_track.add_css_class("pw-bar-track")
        self.pw_bar_fill = Gtk.Box()
        self.pw_bar_fill.add_css_class("pw-bar-medium")
        self.pw_bar_fill.set_size_request(260, 6)
        pw_track.append(self.pw_bar_fill)
        pw_card.append(pw_top); pw_card.append(pw_track)
        box.append(pw_card)

        def update_pw(_r: object) -> None:
            self.password = pw_row.get_text()
            self.password_confirm = pw2_row.get_text()
            if not (self.pw_bar_fill and self.pw_status_lbl):
                return
            for cls in ("pw-bar-weak", "pw-bar-medium", "pw-bar-strong"):
                self.pw_bar_fill.remove_css_class(cls)
            if not self.password or self.password != self.password_confirm:
                self.pw_bar_fill.add_css_class("pw-bar-weak")
                self.pw_bar_fill.set_size_request(110, 6)
                self.pw_status_lbl.set_text("Digite duas senhas iguais" if self.password else "Digite uma senha")
            elif len(self.password) >= 8:
                self.pw_bar_fill.add_css_class("pw-bar-strong")
                self.pw_bar_fill.set_size_request(460, 6)
                self.pw_status_lbl.set_text("Senha Forte ✓")
            else:
                self.pw_bar_fill.add_css_class("pw-bar-medium")
                self.pw_bar_fill.set_size_request(260, 6)
                self.pw_status_lbl.set_text("Senhas coincidem ✓")

        pw_row.connect("changed", update_pw)
        pw2_row.connect("changed", update_pw)
        return box

    # ================================================================== Step 5: Summary
    def _build_summary_step(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.set_margin_top(30)
        box.set_margin_bottom(28)
        box.set_margin_start(30)
        box.set_margin_end(30)

        t = Gtk.Label(label="Confirmar Instalação", xalign=0)
        t.add_css_class("detail-title")
        box.append(t)

        self.summary_grp_host = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        box.append(self.summary_grp_host)

        notice = Adw.Banner()
        notice.set_revealed(True)
        self.summary_notice = notice
        self._rebuild_summary()
        box.append(notice)
        return box

    def _rebuild_summary(self) -> None:
        if self.summary_grp_host is None:
            return
        while True:
            ch = self.summary_grp_host.get_first_child()
            if ch is None:
                break
            self.summary_grp_host.remove(ch)

        grp = Adw.PreferencesGroup()
        grp.set_title(GLib.markup_escape_text("Resumo da Instalação", -1))

        rows = (
            ("Idioma & Fuso", f"{LANGUAGES[self.lang_idx][1]} • {TIMEZONES[self.tz_idx]}"),
            ("Teclado", KEYBOARDS[self.kb_idx][1]),
            ("Ambiente Gráfico", f"{self.selected_de.title} ({self.selected_de.badge})"),
            ("Disco & Formato", f"{self.selected_disk.model} ({self.selected_disk.device}) • {self.selected_disk.size_gb} GB • {self.fs_type.upper()}"),
            ("Usuário & PC", f"{self.full_name} ({self.username}@{self.hostname})"),
        )
        for k, v in rows:
            r = Adw.ActionRow()
            r.set_use_markup(False)
            r.set_title(k)
            r.set_subtitle(v)
            grp.add(r)

        self.summary_grp_host.append(grp)
        if self.summary_notice is not None:
            if self.real_install_mode:
                self.summary_notice.set_title(
                    f"Atenção: o disco {self.selected_disk.device} ({self.selected_disk.size_gb} GB) será formatado ao iniciar."
                )
            else:
                self.summary_notice.set_title("Modo Demonstração: nada será alterado no seu computador atual.")

    # ================================================================== Progress & Done
    def _build_progress_step(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_margin_top(28)
        box.set_margin_bottom(28)
        box.set_margin_start(30)
        box.set_margin_end(30)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        t = Gtk.Label(label="Instalando o Virtus OS...", xalign=0)
        t.add_css_class("detail-title")
        t.set_hexpand(True)
        self.progress_pct_lbl = Gtk.Label(label="5%", xalign=1)
        self.progress_pct_lbl.add_css_class("virtus-store-hero-title")
        hdr.append(t)
        hdr.append(self.progress_pct_lbl)
        box.append(hdr)

        self.slide_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        self.slide_box.add_css_class("slide-card")
        self._render_slide()
        box.append(self.slide_box)

        self.progress_bar = Gtk.ProgressBar()
        self.progress_bar.add_css_class("virtus-progress")
        self.progress_bar.set_fraction(0.05)

        self.progress_status_lbl = Gtk.Label(label="Preparando instalação...", xalign=0)
        self.progress_status_lbl.add_css_class("virtus-card-desc")
        box.append(self.progress_bar)
        box.append(self.progress_status_lbl)

        chk = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        chk.add_css_class("virtus-card")
        self.milestone_labels = []
        for idx, mtext in enumerate(PROGRESS_MILESTONES):
            lbl = Gtk.Label(label=f"{'●' if idx == 0 else '○'}  {mtext}", xalign=0)
            lbl.add_css_class("virtus-card-desc")
            self.milestone_labels.append(lbl)
            chk.append(lbl)
        box.append(chk)

        exp = Gtk.Expander(label="Ver log técnico da instalação")
        tv = Gtk.TextView()
        tv.set_editable(False)
        tv.set_cursor_visible(False)
        tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        tv.add_css_class("install-log-view")
        tv.set_size_request(-1, 110)
        self.log_buffer = tv.get_buffer()
        self._append_log("virtus-installer pronto.")

        log_sw = Gtk.ScrolledWindow()
        log_sw.set_min_content_height(110)
        log_sw.set_child(tv)
        exp.set_child(log_sw)
        box.append(exp)
        return box

    def _render_slide(self) -> None:
        if self.slide_box is None:
            return
        while True:
            ch = self.slide_box.get_first_child()
            if ch is None:
                break
            self.slide_box.remove(ch)

        icon_name, title, desc, asset_name = INSTALL_SLIDES[self._slide_idx % len(INSTALL_SLIDES)]
        asset_path = resolve_asset_path(asset_name) if asset_name else None
        if asset_path is not None:
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(asset_path), 184, 116, True)
                pic = Gtk.Picture.new_for_paintable(Gdk.Texture.new_for_pixbuf(pb))
                pic.set_size_request(184, 116)
                pic.set_can_shrink(True)
                pic.set_content_fit(Gtk.ContentFit.COVER)
                pic.add_css_class("virtus-card")
                pic.set_overflow(Gtk.Overflow.HIDDEN)
                self.slide_box.append(pic)
            except Exception:
                self.slide_box.append(load_brand_logo(icon_name, 78))
        else:
            logo = load_brand_logo(icon_name, 78)
            logo.set_valign(Gtk.Align.CENTER)
            self.slide_box.append(logo)

        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        txt.set_valign(Gtk.Align.CENTER)
        txt.set_hexpand(True)
        tl = Gtk.Label(label=title, xalign=0); tl.add_css_class("virtus-store-hero-title"); tl.set_wrap(True)
        dl = Gtk.Label(label=desc, xalign=0); dl.add_css_class("virtus-store-hero-subtitle"); dl.set_wrap(True)
        txt.append(tl); txt.append(dl)
        self.slide_box.append(txt)

    def _append_log(self, msg: str) -> None:
        if self.log_buffer is None:
            return
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log_buffer.insert(self.log_buffer.get_end_iter(), f"[{stamp}] {msg}\n")

    def _update_progress_ui(self, frac: float, msg: str, active_ms: int) -> None:
        if self.progress_bar:
            self.progress_bar.set_fraction(frac)
        if self.progress_pct_lbl:
            self.progress_pct_lbl.set_text(f"{int(round(frac * 100))}%")
        if self.progress_status_lbl:
            self.progress_status_lbl.set_text(msg)
        for i, lbl in enumerate(self.milestone_labels):
            base = PROGRESS_MILESTONES[i]
            if i < active_ms:
                lbl.set_text(f"✓  {base}")
            elif i == active_ms:
                lbl.set_text(f"●  {base}")
            else:
                lbl.set_text(f"○  {base}")
        self._append_log(msg)

    def _start_installation(self) -> None:
        self.wizard_stack.set_visible_child_name("progress")
        self._update_stepper_visuals(all_done=True)
        self._sync_footer()
        self._slide_timer_id = GLib.timeout_add(3400, self._advance_slide)

        if self.real_install_mode:
            self._run_real_install()
        else:
            self._run_demo_install()

    def _advance_slide(self) -> bool:
        self._slide_idx = (self._slide_idx + 1) % len(INSTALL_SLIDES)
        self._render_slide()
        return True

    def _run_demo_install(self) -> None:
        phases = [
            (0.16, f"Simulando particionamento em {self.selected_disk.device} ({self.fs_type.upper()})...", 0),
            (0.38, "Extraindo base Ubuntu 26.04 LTS...", 1),
            (0.56, f"Configurando {LANGUAGES[self.lang_idx][1]} e fuso {TIMEZONES[self.tz_idx]}...", 2),
            (0.72, f"Aplicando ambiente gráfico {self.selected_de.title}...", 3),
            (0.86, f"Criando conta {self.username}@{self.hostname}...", 4),
            (0.96, "Instalando bootloader GRUB UEFI...", 5),
            (1.00, "Virtus OS pronto!", 6),
        ]
        state = {"i": 0}

        def tick() -> bool:
            idx = state["i"]
            if idx >= len(phases):
                self._finish_install()
                return False
            frac, msg, ms = phases[idx]
            self._update_progress_ui(frac, msg, ms)
            state["i"] = idx + 1
            return True

        tick()
        self._demo_timer_id = GLib.timeout_add(1000, tick)

    def _run_real_install(self) -> None:
        backend = APP_ROOT / "install_backend.sh"
        cmd = [
            "pkexec",
            str(backend),
            self.selected_disk.device,
            self.fs_type,
            LANGUAGES[self.lang_idx][0],
            KEYBOARDS[self.kb_idx][0],
            TIMEZONES[self.tz_idx],
            self.hostname,
            self.full_name,
            self.username,
            self.password,
            "1" if self.autologin else "0",
            "gamer",
            "erase",
            self.selected_de.key,
        ]

        def worker() -> None:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            assert proc.stdout is not None
            last_err = "Instalação cancelada ou falhou."
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                if line.startswith("PROGRESS:"):
                    parts = line.split(":", 2)
                    if len(parts) == 3:
                        pct = int(parts[1]) / 100.0
                        msg = parts[2]
                        ms_idx = min(len(PROGRESS_MILESTONES), int(pct * len(PROGRESS_MILESTONES)))
                        GLib.idle_add(lambda f=pct, m=msg, k=ms_idx: (self._update_progress_ui(f, m, k), False)[-1])
                else:
                    last_err = line
                    GLib.idle_add(lambda m=line: (self._append_log(m), False)[-1])
            rc = proc.wait()
            if rc == 0:
                GLib.idle_add(lambda: (self._finish_install(), False)[-1])
            else:
                if self._slide_timer_id is not None:
                    GLib.idle_add(lambda: (GLib.source_remove(self._slide_timer_id) if self._slide_timer_id else None, setattr(self, "_slide_timer_id", None), False)[-1])
                GLib.idle_add(lambda err=last_err: (self._show_toast(f"Erro: {err}"), self._go_step(len(STEP_ORDER) - 1), False)[-1])

        threading.Thread(target=worker, daemon=True).start()

    def _finish_install(self) -> None:
        if self._slide_timer_id is not None:
            GLib.source_remove(self._slide_timer_id)
            self._slide_timer_id = None
        if self._demo_timer_id is not None:
            GLib.source_remove(self._demo_timer_id)
            self._demo_timer_id = None
        if self.done_summary_lbl:
            self.done_summary_lbl.set_text(
                f"{self.selected_de.title} • {self.selected_disk.device} ({self.fs_type.upper()}) • {self.username}@{self.hostname}"
            )
        self.wizard_stack.set_visible_child_name("done")
        self._sync_footer()

    def _build_done_step(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.set_margin_top(48)
        box.set_margin_bottom(32)
        box.set_margin_start(30)
        box.set_margin_end(30)

        logo = load_brand_logo("virtus-os", 96)
        logo.set_halign(Gtk.Align.CENTER)
        box.append(logo)

        title = Gtk.Label(label="Virtus OS instalado com sucesso!")
        title.add_css_class("installer-hero-title")
        title.set_halign(Gtk.Align.CENTER)

        sub = Gtk.Label(
            label="Reinicie para entrar no seu sistema pronto para jogar."
            if self.real_install_mode
            else "Simulação concluída com segurança!"
        )
        sub.add_css_class("installer-hero-sub")
        sub.set_justify(Gtk.Justification.CENTER)
        sub.set_wrap(True)

        self.done_summary_lbl = Gtk.Label(label="")
        self.done_summary_lbl.add_css_class("virtus-tag")
        self.done_summary_lbl.set_halign(Gtk.Align.CENTER)

        box.append(title)
        box.append(sub)
        box.append(self.done_summary_lbl)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        btns.set_halign(Gtk.Align.CENTER)
        btns.set_margin_top(8)

        close_btn = Gtk.Button(label="Concluir")
        close_btn.add_css_class("virtus-btn-primary")
        close_btn.connect("clicked", lambda *_: self.close())
        btns.append(close_btn)

        if self.real_install_mode:
            reb_btn = Gtk.Button(label="Reiniciar Agora")
            reb_btn.add_css_class("virtus-btn-launch")
            reb_btn.connect("clicked", lambda *_: subprocess.run(["systemctl", "reboot"], check=False))
            btns.append(reb_btn)

        box.append(btns)
        return box

    # ================================================================== Interactive Live Preview
    def _build_live_preview_shell(self) -> Gtk.Widget:
        overlay = Gtk.Overlay()
        overlay.add_css_class("live-desktop-root")
        overlay.set_overflow(Gtk.Overflow.HIDDEN)

        wall_pic = Gtk.Picture()
        wall_pic.set_can_shrink(True)
        wall_pic.set_content_fit(Gtk.ContentFit.COVER)
        wall_pic.set_hexpand(True)
        wall_pic.set_vexpand(True)
        self.live_wallpaper_pic = wall_pic
        path = resolve_asset_path("virtus-wallpaper.png")
        if path is not None:
            wall_pic.set_filename(str(path))
        overlay.set_child(wall_pic)

        desk = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        topbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        topbar.add_css_class("live-topbar")
        sp1 = Gtk.Box(); sp1.set_hexpand(True); topbar.append(sp1)
        self.live_clock_lbl = Gtk.Label(label=datetime.now().strftime("%d de %b  %H:%M"))
        self.live_clock_lbl.add_css_class("step-title")
        topbar.append(self.live_clock_lbl)
        sp2 = Gtk.Box(); sp2.set_hexpand(True); topbar.append(sp2)

        self.live_cpu_chip = Gtk.Label(label="CPU --%"); self.live_cpu_chip.add_css_class("live-metric-chip")
        self.live_ram_chip = Gtk.Label(label="RAM --"); self.live_ram_chip.add_css_class("live-metric-chip")
        topbar.append(self.live_cpu_chip); topbar.append(self.live_ram_chip)
        desk.append(topbar)

        center = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        center.set_vexpand(True); center.set_valign(Gtk.Align.CENTER); center.set_halign(Gtk.Align.CENTER)

        glass = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        glass.add_css_class("live-glass-window")
        glass.set_overflow(Gtk.Overflow.HIDDEN)
        glass.set_size_request(620, -1)

        ghead = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ghead.add_css_class("live-glass-header")
        red = Gtk.Button(); red.add_css_class("traffic-btn"); red.add_css_class("traffic-close")
        red.set_child(Gtk.Label(label="×"))
        red.connect("clicked", lambda *_: self._exit_live_preview())
        ghead.append(red)

        gt = Gtk.Label(label="Prévia do Virtus OS", xalign=0)
        gt.add_css_class("virtus-card-title"); gt.set_hexpand(True); gt.set_margin_start(8)
        ghead.append(gt)

        inst_b = Gtk.Button(label="Instalar Virtus OS →")
        inst_b.add_css_class("virtus-btn-primary")
        inst_b.connect("clicked", lambda *_: self._exit_live_preview(target_step=1))
        ghead.append(inst_b)
        glass.append(ghead)

        gbody = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        gbody.set_margin_top(14); gbody.set_margin_bottom(22); gbody.set_margin_start(22); gbody.set_margin_end(22)
        gbody.append(load_brand_logo("virtus-os", 64))
        itxt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        itxt.set_valign(Gtk.Align.CENTER)
        itl = Gtk.Label(label="Desktop Minimalista KDE Plasma 6", xalign=0); itl.add_css_class("virtus-store-hero-title")
        idl = Gtk.Label(label="Use o dock abaixo para experimentar Store, Hub e Luxmc, ou clique em Instalar Virtus OS.", xalign=0)
        idl.add_css_class("virtus-card-desc"); idl.set_wrap(True)
        itxt.append(itl); itxt.append(idl)
        gbody.append(itxt)
        glass.append(gbody)
        center.append(glass)
        desk.append(center)

        dock_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        dock_wrap.set_halign(Gtk.Align.CENTER); dock_wrap.set_margin_bottom(14)
        dock = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dock.add_css_class("live-dock")
        for ico, tip, cb in (
            ("virtus-store", "Virtus Store", lambda: self._launch_app("store")),
            ("virtus-hub", "Virtus Hub", lambda: self._launch_app("hub")),
            ("luxmc", "Luxmc", lambda: self._launch_app("luxmc")),
            ("virtus-os", "Instalar Virtus OS", lambda: self._exit_live_preview(target_step=1)),
        ):
            db = Gtk.Button(); db.add_css_class("live-dock-item"); db.set_tooltip_text(tip)
            db.set_child(load_brand_logo(ico, 34))
            db.connect("clicked", lambda *_, fn=cb: fn())
            dock.append(db)
        dock_wrap.append(dock)
        desk.append(dock_wrap)

        overlay.add_overlay(desk)
        return overlay

    def _update_live_preview_metrics(self) -> bool:
        if not self._in_live_preview:
            return False
        cpu, ram, _temp = read_live_mini_metrics()
        if self.live_cpu_chip:
            self.live_cpu_chip.set_text(f"CPU {cpu}%")
        if self.live_ram_chip:
            self.live_ram_chip.set_text(ram)
        return True

    def _launch_app(self, which: str) -> None:
        if which == "store":
            subprocess.Popen([sys.executable, str(PROJECT_APPS_DIR / "virtus-store" / "virtus_store.py")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        elif which == "hub":
            subprocess.Popen([sys.executable, str(PROJECT_APPS_DIR / "virtus-hub" / "virtus_hub.py")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        elif which == "luxmc" and shutil.which("luxmc"):
            subprocess.Popen(["luxmc"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


class VirtusInstallerApp(Adw.Application):
    def __init__(self, smoke_test: bool = False, real_install: bool = False) -> None:
        super().__init__(application_id="com.virtusos.Installer")
        self.smoke_test = smoke_test
        self.real_install = real_install
        self.connect("activate", self._on_activate)

    def _on_activate(self, _app: Adw.Application) -> None:
        configure_dark_adwaita()
        load_virtus_css()
        win = VirtusInstallerWindow(self, smoke_test=self.smoke_test, real_install=self.real_install)
        win.present()
        if self.smoke_test:
            GLib.timeout_add(300, lambda: (win.close(), self.quit(), False)[-1])


def main() -> int:
    parser = argparse.ArgumentParser(description="Virtus OS Installer")
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--real-install", action="store_true")
    args = parser.parse_args()
    return VirtusInstallerApp(smoke_test=args.smoke_test, real_install=args.real_install).run(None)


if __name__ == "__main__":
    raise SystemExit(main())
