#!/usr/bin/env python3
"""Virtus OS First-Boot Welcome (OOBE) — Network, Zorin Layout, GPU Drivers & Launchers."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import threading

APP_ROOT = Path(__file__).resolve().parent
PROJECT_APPS_DIR = APP_ROOT.parent
for p in (
    str(PROJECT_APPS_DIR),
    str(APP_ROOT),
    str(PROJECT_APPS_DIR / "virtus-hub"),
    str(PROJECT_APPS_DIR / "virtus-store"),
    str(PROJECT_APPS_DIR / "virtus-installer"),
):
    if p not in sys.path:
        sys.path.insert(0, p)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from backend import FlatpakBackend  # noqa: E402
from common.virtus_ui import (  # noqa: E402
    apply_accent_override,
    configure_dark_adwaita,
    create_app_monogram,
    create_virtus_headerbar,
    load_brand_logo,
    load_virtus_css,
    resolve_asset_path,
    resolve_brand_icon_path,
)
from deb_backend import DebBackend  # noqa: E402
from disks import (  # noqa: E402
    detect_hardware_summary,
    detect_network_status,
    is_live_iso,
)
from system_info import (  # noqa: E402
    detect_gpu_driver_status,
    install_gpu_driver_async,
)

OOBE_FLAG = Path.home() / ".config" / "virtus" / "oobe_done"
PREFS_PATH = Path.home() / ".config" / "virtus" / "preferences.json"

OOBE_STEPS: tuple[tuple[str, str, str], ...] = (
    ("welcome", "Boas-Vindas", "Hardware & Rede"),
    ("style", "Visual do Desktop", "Layout & Cores"),
    ("gaming", "Drivers & Jogos", "GPU & Launchers"),
    ("ready", "Tudo Pronto", "Começar a usar"),
)

OOBE_LAYOUTS: tuple[tuple[str, str, str], ...] = (
    ("virtus", "Virtus (macOS / GNOME)", "Barra superior limpa + dock central"),
    ("minimal", "Gamer Foco Total", "Dock inteligente que some no jogo"),
    ("windows", "Estilo Windows 11", "Menu e apps centralizados embaixo"),
    ("classic", "Clássico", "Barra inferior tradicional completa"),
)

OOBE_ACCENTS: tuple[tuple[str, str], ...] = (
    ("#6E4BFF", "Violeta"),
    ("#2563EB", "Safira"),
    ("#00E5FF", "Ciano"),
    ("#27C93F", "Esmeralda"),
    ("#FF5F56", "Rubi"),
    ("#FFBD2E", "Âmbar"),
)

OOBE_LAUNCHERS: tuple[tuple[str, str, str, str, str], ...] = (
    ("luxmc", "Luxmc", "deb", "luxmc", "Launcher Minecraft Linux"),
    ("com.valvesoftware.Steam", "Steam", "flatpak", "com.valvesoftware.Steam", "Biblioteca PC + Proton"),
    ("org.vinegarhq.Sober", "Sober", "flatpak", "org.vinegarhq.Sober", "Roblox nativo Wayland"),
    ("com.heroicgameslauncher.hgl", "Heroic Games", "flatpak", "com.heroicgameslauncher.hgl", "Epic, GOG & Amazon"),
    ("dev.vencord.Vesktop", "Vesktop", "flatpak", "dev.vencord.Vesktop", "Discord com áudio Wayland"),
    ("com.obsproject.Studio", "OBS Studio", "flatpak", "com.obsproject.Studio", "Gravação e stream"),
)


class VirtusWelcomeWindow(Adw.ApplicationWindow):
    """Streamlined 4-step First-Boot OOBE Assistant for Virtus OS."""

    def __init__(self, app: Adw.Application, smoke_test: bool = False) -> None:
        super().__init__(application=app)
        self.set_title("Bem-vindo ao Virtus OS")
        self.set_default_size(980, 610)
        self.set_size_request(820, 540)
        self.add_css_class("virtus-window")

        self.smoke_test = smoke_test
        self.hw = detect_hardware_summary()
        self.net = detect_network_status()
        self.gpu_drv = detect_gpu_driver_status()
        self.deb_backend = DebBackend()
        self.fp_backend = FlatpakBackend()

        self.prefs = self._load_prefs()
        self.current_idx = 0
        self.dont_show_again = True
        self.selected_launchers: set[str] = {"luxmc", "com.valvesoftware.Steam"}
        self._installing_launchers = False

        self.stepper_btns: list[Gtk.Button] = []
        self.step_circles: list[Gtk.Label] = []
        self.layout_btns: dict[str, Gtk.Button] = {}
        self.launcher_btns: dict[str, Gtk.Button] = {}
        self.net_pill: Gtk.Label | None = None
        self.net_desc_lbl: Gtk.Label | None = None
        self.back_btn: Gtk.Button | None = None
        self.next_btn: Gtk.Button | None = None
        self.install_sel_btn: Gtk.Button | None = None

        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.toast_overlay.set_child(outer)

        t_lbl = Gtk.Label(label="Assistente Inicial • Virtus OS")
        t_lbl.add_css_class("toolbar-title")
        outer.append(create_virtus_headerbar(self, title_widget=t_lbl))

        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        split.set_vexpand(True)
        outer.append(split)

        split.append(self._build_art_sidebar())

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        right.set_hexpand(True)
        right.set_vexpand(True)

        self.stack = Gtk.Stack()
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.stack.set_transition_duration(180)

        self.stack.add_named(self._wrap_page(self._build_step_welcome()), "welcome")
        self.stack.add_named(self._wrap_page(self._build_step_style()), "style")
        self.stack.add_named(self._wrap_page(self._build_step_gaming()), "gaming")
        self.stack.add_named(self._wrap_page(self._build_step_ready()), "ready")

        right.append(self.stack)
        right.append(self._build_footer())
        split.append(right)

        self._go_step(0)

        if smoke_test:
            for idx in range(len(OOBE_STEPS)):
                self._go_step(idx)
            self._go_step(0)

    def _load_prefs(self) -> dict[str, object]:
        base: dict[str, object] = {"layout_preset": "virtus", "accent": "#6E4BFF"}
        try:
            if PREFS_PATH.exists():
                data = json.loads(PREFS_PATH.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    base.update(data)
        except Exception:
            pass
        return base

    def _save_pref(self, key: str, value: object) -> None:
        self.prefs[key] = value
        if self.smoke_test:
            return
        try:
            PREFS_PATH.parent.mkdir(parents=True, exist_ok=True)
            PREFS_PATH.write_text(json.dumps(self.prefs, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _show_toast(self, text: str) -> None:
        toast = Adw.Toast.new(text)
        toast.set_timeout(3)
        self.toast_overlay.add_toast(toast)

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

    def _build_art_sidebar(self) -> Gtk.Widget:
        art = Gtk.Overlay()
        art.add_css_class("installer-art-panel")
        art.set_size_request(272, -1)
        art.set_overflow(Gtk.Overflow.HIDDEN)

        wall = Gtk.Picture()
        wall.set_can_shrink(True)
        wall.set_content_fit(Gtk.ContentFit.COVER)
        wpath = resolve_asset_path("virtus-wallpaper.png")
        if wpath is not None:
            wall.set_filename(str(wpath))
        art.set_child(wall)

        scrim = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        scrim.add_css_class("installer-art-scrim")
        scrim.set_vexpand(True)

        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        brand.append(load_brand_logo("virtus-os", 46))
        btxt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        btxt.set_valign(Gtk.Align.CENTER)
        bn = Gtk.Label(label="Virtus OS", xalign=0); bn.add_css_class("virtus-card-title")
        bv = Gtk.Label(label="PRIMEIRO ACESSO", xalign=0); bv.add_css_class("installer-brand-sub")
        btxt.append(bn); btxt.append(bv)
        brand.append(btxt)
        scrim.append(brand)

        steps_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        steps_box.set_vexpand(True)
        for idx, (_key, stitle, ssub) in enumerate(OOBE_STEPS):
            btn = Gtk.Button()
            btn.add_css_class("stepper-btn-active" if idx == 0 else "stepper-btn")
            btn.connect("clicked", lambda *_, i=idx: self._go_step(i))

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

        hw_lbl = Gtk.Label(label=f"{self.hw.cpu} • {self.hw.ram_gb} GB", xalign=0)
        hw_lbl.add_css_class("installer-hw-box")
        hw_lbl.set_ellipsize(3)
        scrim.append(hw_lbl)

        art.add_overlay(scrim)
        return art

    def _build_footer(self) -> Gtk.Box:
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bar.add_css_class("installer-footer-bar")

        self.back_btn = Gtk.Button(label="← Voltar")
        self.back_btn.add_css_class("virtus-btn-ghost")
        self.back_btn.connect("clicked", lambda *_: self._go_step(self.current_idx - 1))

        sp = Gtk.Box(); sp.set_hexpand(True)

        self.next_btn = Gtk.Button(label="Continuar →")
        self.next_btn.add_css_class("virtus-btn-primary")
        self.next_btn.connect("clicked", lambda *_: self._on_next())

        bar.append(self.back_btn)
        bar.append(sp)
        bar.append(self.next_btn)
        return bar

    def _go_step(self, idx: int) -> None:
        self.current_idx = max(0, min(len(OOBE_STEPS) - 1, idx))
        self.stack.set_visible_child_name(OOBE_STEPS[self.current_idx][0])
        for i, (b, c) in enumerate(zip(self.stepper_btns, self.step_circles)):
            for cls in ("stepper-btn", "stepper-btn-active", "stepper-btn-done"):
                b.remove_css_class(cls)
            for cls in ("step-circle", "step-circle-active", "step-circle-done"):
                c.remove_css_class(cls)
            if i < self.current_idx:
                b.add_css_class("stepper-btn-done"); c.add_css_class("step-circle-done"); c.set_text("✓")
            elif i == self.current_idx:
                b.add_css_class("stepper-btn-active"); c.add_css_class("step-circle-active"); c.set_text(str(i + 1))
            else:
                b.add_css_class("stepper-btn"); c.add_css_class("step-circle"); c.set_text(str(i + 1))
        if self.back_btn:
            self.back_btn.set_visible(self.current_idx > 0)
        if self.next_btn:
            self.next_btn.set_label("Concluir" if self.current_idx == len(OOBE_STEPS) - 1 else "Continuar →")

    def _on_next(self) -> None:
        if self.current_idx < len(OOBE_STEPS) - 1:
            self._go_step(self.current_idx + 1)
            return
        self._finish_oobe()

    def _finish_oobe(self) -> None:
        if self.dont_show_again and not self.smoke_test:
            try:
                OOBE_FLAG.parent.mkdir(parents=True, exist_ok=True)
                OOBE_FLAG.write_text("done\n", encoding="utf-8")
            except OSError:
                pass
        self.close()

    # ------------------------------------------------------------------ Step 1: Welcome & Network
    def _build_step_welcome(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.set_margin_top(30); box.set_margin_bottom(28); box.set_margin_start(28); box.set_margin_end(28)

        t = Gtk.Label(label="Bem-vindo ao seu novo Virtus OS!", xalign=0)
        t.add_css_class("installer-hero-title")
        s = Gtk.Label(
            label="Vamos conferir sua internet, personalizar o visual do desktop e deixar drivers e launchers prontos para jogar.",
            xalign=0,
        )
        s.add_css_class("installer-hero-sub")
        s.set_wrap(True)
        box.append(t)
        box.append(s)

        pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for ptxt, pcls in (
            (self.hw.cpu, "readiness-pill-info"),
            (self.hw.gpu, "readiness-pill-info"),
            (f"{self.hw.ram_gb} GB RAM", "readiness-pill"),
        ):
            pl = Gtk.Label(label=ptxt)
            pl.add_css_class(pcls)
            pills.append(pl)
        box.append(pills)

        net_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        net_card.add_css_class("virtus-card")
        ic = Gtk.Image.new_from_icon_name(
            "network-wireless-symbolic" if "Wi-Fi" in self.net.iface_type else "network-wired-symbolic"
        )
        ic.set_pixel_size(28)

        ninfo = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        ninfo.set_hexpand(True)
        nrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        nt = Gtk.Label(label="Conexão com a Internet", xalign=0); nt.add_css_class("virtus-card-title")
        self.net_pill = Gtk.Label(label="Conectado ✓" if self.net.connected else "Sem conexão")
        self.net_pill.add_css_class("status-pill-ok" if self.net.connected else "virtus-tag")
        nrow.append(nt); nrow.append(self.net_pill)

        self.net_desc_lbl = Gtk.Label(
            label=f"{self.net.iface_type} ({self.net.connection_name}) • IP {self.net.ip_addr}"
            if self.net.connected
            else "Conecte um cabo Ethernet ou selecione seu Wi-Fi nas Configurações.",
            xalign=0,
        )
        self.net_desc_lbl.add_css_class("virtus-card-desc")
        self.net_desc_lbl.set_wrap(True)
        ninfo.append(nrow); ninfo.append(self.net_desc_lbl)

        net_btn = Gtk.Button(label="Configurar Wi-Fi")
        net_btn.add_css_class("virtus-btn-ghost")
        net_btn.set_valign(Gtk.Align.CENTER)
        net_btn.connect("clicked", lambda *_: self._open_network_settings())

        net_card.append(ic); net_card.append(ninfo); net_card.append(net_btn)
        box.append(net_card)
        return box

    def _open_network_settings(self) -> None:
        ss = shutil.which("systemsettings")
        if ss:
            subprocess.Popen([ss, "kcm_networkmanagement"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        else:
            self._show_toast("Abra as Configurações de Rede pelo ícone no topo direito.")

    # ------------------------------------------------------------------ Step 2: Visual Style
    def _build_step_style(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.set_margin_top(26); box.set_margin_bottom(26); box.set_margin_start(28); box.set_margin_end(28)

        t = Gtk.Label(label="Escolha o estilo do seu Desktop", xalign=0)
        t.add_css_class("detail-title")
        box.append(t)

        lgrid = Gtk.Grid()
        lgrid.set_column_homogeneous(True)
        lgrid.set_column_spacing(12)
        lgrid.set_row_spacing(12)
        cur_l = str(self.prefs.get("layout_preset", "virtus"))
        for idx, (lk, lt, ld) in enumerate(OOBE_LAYOUTS):
            btn = Gtk.Button()
            btn.add_css_class("zorin-layout-card-active" if lk == cur_l else "zorin-layout-card")
            btn.connect("clicked", lambda *_, k=lk, nm=lt: self._select_layout(k, nm))
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            tl = Gtk.Label(label=lt, xalign=0); tl.add_css_class("virtus-card-title")
            dl = Gtk.Label(label=ld, xalign=0); dl.add_css_class("virtus-card-desc"); dl.set_wrap(True)
            inner.append(tl); inner.append(dl)
            btn.set_child(inner)
            self.layout_btns[lk] = btn
            lgrid.attach(btn, idx % 2, idx // 2, 1, 1)
        box.append(lgrid)

        acc_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        acc_card.add_css_class("virtus-card")
        al = Gtk.Label(label="Cor de Destaque:", xalign=0); al.add_css_class("virtus-card-title"); al.set_hexpand(True)
        acc_card.append(al)
        for hx, nm in OOBE_ACCENTS:
            ab = Gtk.Button(label=nm)
            ab.add_css_class("virtus-btn-ghost")
            ab.connect(
                "clicked",
                lambda *_, h=hx, n=nm: (
                    apply_accent_override(h),
                    self._save_pref("accent", h),
                    self._show_toast(f"Cor '{n}' aplicada!"),
                ),
            )
            acc_card.append(ab)
        box.append(acc_card)
        return box

    def _select_layout(self, key: str, name: str) -> None:
        self._save_pref("layout_preset", key)
        for k, b in self.layout_btns.items():
            b.remove_css_class("zorin-layout-card-active")
            b.remove_css_class("zorin-layout-card")
            b.add_css_class("zorin-layout-card-active" if k == key else "zorin-layout-card")
        self._show_toast(f"Estilo '{name}' salvo!")

    # ------------------------------------------------------------------ Step 3: GPU Drivers & Launchers
    def _build_step_gaming(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_margin_top(26); box.set_margin_bottom(26); box.set_margin_start(28); box.set_margin_end(28)

        t = Gtk.Label(label="Drivers GPU & Launchers Favoritos", xalign=0)
        t.add_css_class("detail-title")
        box.append(t)

        # GPU Driver Card
        drv_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        drv_card.add_css_class("virtus-card")
        dic = Gtk.Image.new_from_icon_name("video-display-symbolic")
        dic.set_pixel_size(28)
        dinfo = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        dinfo.set_hexpand(True)
        dt = Gtk.Label(label=f"GPU: {self.gpu_drv.gpu_name}", xalign=0); dt.add_css_class("virtus-card-title"); dt.set_ellipsize(3)
        ds = Gtk.Label(label=self.gpu_drv.summary, xalign=0); ds.add_css_class("virtus-card-desc"); ds.set_wrap(True)
        dinfo.append(dt); dinfo.append(ds)

        mode = "nvidia" if self.gpu_drv.vendor == "NVIDIA" else "mesa"
        dbtn = Gtk.Button(label="Instalar NVIDIA" if mode == "nvidia" else "Verificar Vulkan")
        dbtn.add_css_class("virtus-btn-primary")
        dbtn.set_valign(Gtk.Align.CENTER)
        dbtn.connect(
            "clicked",
            lambda b, m=mode: (
                b.set_sensitive(False),
                install_gpu_driver_async(m, lambda _ok, msg: (b.set_sensitive(True), self._show_toast(msg))),
            ),
        )
        drv_card.append(dic); drv_card.append(dinfo); drv_card.append(dbtn)
        box.append(drv_card)

        lhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        lt = Gtk.Label(label="Selecione o que deseja instalar já:", xalign=0); lt.add_css_class("virtus-card-title"); lt.set_hexpand(True)
        self.install_sel_btn = Gtk.Button(label="Instalar Selecionados")
        self.install_sel_btn.add_css_class("virtus-btn-primary")
        self.install_sel_btn.connect("clicked", lambda *_: self._install_selected_launchers())
        lhdr.append(lt); lhdr.append(self.install_sel_btn)
        box.append(lhdr)

        lgrid = Gtk.Grid()
        lgrid.set_column_homogeneous(True)
        lgrid.set_column_spacing(10)
        lgrid.set_row_spacing(10)
        for idx, (aid, name, _src, ico, desc) in enumerate(OOBE_LAUNCHERS):
            btn = Gtk.Button()
            active = aid in self.selected_launchers
            btn.add_css_class("starter-app-btn-active" if active else "starter-app-btn")
            btn.connect("clicked", lambda *_, k=aid: self._toggle_launcher(k))

            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            if resolve_brand_icon_path(ico) is not None:
                icw: Gtk.Widget = load_brand_logo(ico, 38)
            else:
                icw = create_app_monogram(name, "#4F46E5", 38)
            meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            meta.set_hexpand(True); meta.set_valign(Gtk.Align.CENTER)
            l1 = Gtk.Label(label=name, xalign=0); l1.add_css_class("virtus-card-title")
            l2 = Gtk.Label(label=desc, xalign=0); l2.add_css_class("virtus-card-desc")
            meta.append(l1); meta.append(l2)
            r.append(icw); r.append(meta)
            btn.set_child(r)
            self.launcher_btns[aid] = btn
            lgrid.attach(btn, idx % 2, idx // 2, 1, 1)
        box.append(lgrid)
        return box

    def _toggle_launcher(self, aid: str) -> None:
        if aid in self.selected_launchers:
            self.selected_launchers.remove(aid)
        else:
            self.selected_launchers.add(aid)
        for k, btn in self.launcher_btns.items():
            btn.remove_css_class("starter-app-btn-active")
            btn.remove_css_class("starter-app-btn")
            btn.add_css_class("starter-app-btn-active" if k in self.selected_launchers else "starter-app-btn")

    def _install_selected_launchers(self) -> None:
        if self._installing_launchers or not self.selected_launchers:
            return
        targets = [x for x in OOBE_LAUNCHERS if x[0] in self.selected_launchers]
        self._installing_launchers = True
        if self.install_sel_btn:
            self.install_sel_btn.set_sensitive(False)
            self.install_sel_btn.set_label(f"Instalando ({len(targets)})...")

        def worker() -> None:
            debs = [x[0] for x in targets if x[2] == "deb"]
            fps = [x[0] for x in targets if x[2] == "flatpak"]
            errs: list[str] = []
            if debs and self.deb_backend.pkexec and self.deb_backend.apt_get:
                p = subprocess.run(
                    [self.deb_backend.pkexec, "env", "DEBIAN_FRONTEND=noninteractive", self.deb_backend.apt_get, "install", "-y", *debs],
                    capture_output=True, text=True, timeout=600, check=False,
                )
                if p.returncode != 0:
                    errs.append("APT falhou/cancelado")
            fp_bin = shutil.which("flatpak")
            for fid in fps:
                if not fp_bin:
                    break
                p = subprocess.run([fp_bin, "install", "-y", "--noninteractive", "flathub", fid], capture_output=True, text=True, timeout=600, check=False)
                if p.returncode != 0:
                    errs.append(f"{fid} falhou")

            def finish() -> bool:
                self._installing_launchers = False
                if self.install_sel_btn:
                    self.install_sel_btn.set_sensitive(True)
                    self.install_sel_btn.set_label("Instalar Selecionados")
                self._show_toast("Apps selecionados instalados!" if not errs else "; ".join(errs))
                return False

            GLib.idle_add(finish)

        threading.Thread(target=worker, daemon=True).start()

    # ------------------------------------------------------------------ Step 4: Ready
    def _build_step_ready(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        box.set_margin_top(42); box.set_margin_bottom(28); box.set_margin_start(28); box.set_margin_end(28)

        logo = load_brand_logo("virtus-os", 92)
        logo.set_halign(Gtk.Align.CENTER)
        box.append(logo)

        t = Gtk.Label(label="Virtus OS pronto para jogar!")
        t.add_css_class("installer-hero-title")
        t.set_halign(Gtk.Align.CENTER)
        s = Gtk.Label(
            label="Você sempre pode abrir a Virtus Store para baixar jogos ou o Virtus Hub para ajustar performance e visual."
        )
        s.add_css_class("installer-hero-sub")
        s.set_justify(Gtk.Justification.CENTER)
        s.set_wrap(True)
        box.append(t); box.append(s)

        grp = Adw.PreferencesGroup()
        sw = Adw.SwitchRow()
        sw.set_use_markup(False)
        sw.set_title("Não mostrar novamente ao ligar")
        sw.set_subtitle("Você ainda poderá abrir pelo menu de aplicativos")
        sw.set_active(self.dont_show_again)
        sw.connect("notify::active", lambda r, _p: setattr(self, "dont_show_again", r.get_active()))
        grp.add(sw)
        box.append(grp)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.set_halign(Gtk.Align.CENTER)
        b_store = Gtk.Button(label="Abrir Virtus Store")
        b_store.add_css_class("virtus-btn-ghost")
        b_store.connect(
            "clicked",
            lambda *_: subprocess.Popen([sys.executable, str(PROJECT_APPS_DIR / "virtus-store" / "virtus_store.py")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True),
        )
        b_hub = Gtk.Button(label="Abrir Virtus Hub")
        b_hub.add_css_class("virtus-btn-ghost")
        b_hub.connect(
            "clicked",
            lambda *_: subprocess.Popen([sys.executable, str(PROJECT_APPS_DIR / "virtus-hub" / "virtus_hub.py")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True),
        )
        row.append(b_store); row.append(b_hub)
        box.append(row)
        return box


class VirtusWelcomeApp(Adw.Application):
    def __init__(self, smoke_test: bool = False) -> None:
        super().__init__(application_id="com.virtusos.Welcome")
        self.smoke_test = smoke_test
        self.connect("activate", self._on_activate)

    def _on_activate(self, _app: Adw.Application) -> None:
        configure_dark_adwaita()
        load_virtus_css()
        win = VirtusWelcomeWindow(self, smoke_test=self.smoke_test)
        win.present()
        if self.smoke_test:
            GLib.timeout_add(300, lambda: (win.close(), self.quit(), False)[-1])


def main() -> int:
    parser = argparse.ArgumentParser(description="Virtus OS First-Boot Welcome (OOBE)")
    parser.add_argument("--first-boot", action="store_true", help="Abre apenas no 1º boot do sistema instalado")
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()

    if args.first_boot and (OOBE_FLAG.exists() or is_live_iso()):
        return 0

    return VirtusWelcomeApp(smoke_test=args.smoke_test).run(None)


if __name__ == "__main__":
    raise SystemExit(main())
