#!/usr/bin/env python3
"""Virtus Store — Instant-tab App Center with Flathub + 42+ Native .deb Apps + Luxmc."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent
PROJECT_APPS_DIR = APP_ROOT.parent
if str(PROJECT_APPS_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_APPS_DIR))
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from backend import FlatpakBackend, InstalledAppInfo, PendingUpdateInfo  # noqa: E402
from catalog import (  # noqa: E402
    BOTTOM_SECTIONS,
    FALLBACK_APPS,
    FALLBACK_BY_ID,
    GAME_NIGHT_IDS,
    HERO_LOGO_IDS,
    TOP_SECTIONS,
    NavSection,
)
from common.virtus_ota import (  # noqa: E402
    OtaCheckResult,
    apply_ota_async,
    check_ota_async,
    get_local_version,
)
from common.virtus_ui import (  # noqa: E402
    configure_dark_adwaita,
    create_app_monogram,
    create_virtus_headerbar,
    load_brand_logo,
    load_virtus_css,
    resolve_asset_path,
    resolve_brand_icon_path,
)
from deb_backend import (  # noqa: E402
    DEB_CATEGORIES,
    FLATPAK_TO_DEB_MAP,
    AptUpdateInfo,
    DebBackend,
    DebPackageInfo,
)
from flathub_api import AppDetail, AppSummary, FlathubClient, ImageLoader  # noqa: E402


class VirtusStoreWindow(Adw.ApplicationWindow):
    """Main Virtus Store window with instant persistent tabs, Luxmc showcase, and 42+ .deb logos."""

    def __init__(
        self,
        app: Adw.Application,
        smoke_test: bool = False,
        initial_deb: Path | None = None,
    ) -> None:
        super().__init__(application=app)
        self.set_title("Virtus Store")
        self.set_default_size(1240, 790)
        self.set_size_request(920, 600)
        self.add_css_class("virtus-window")

        self.smoke_test = smoke_test
        self.backend = FlatpakBackend()
        self.deb_backend = DebBackend()
        self.api = FlathubClient()
        self.images = ImageLoader()

        self.installed_apps: dict[str, InstalledAppInfo] = {}
        self.curated_debs: list[DebPackageInfo] = self.deb_backend.get_curated_fallback()
        self.pending_updates: list[PendingUpdateInfo] = []
        self.pending_apt_updates: list[AptUpdateInfo] = []
        self.busy_ids: set[str] = set()
        self.known_apps: dict[str, AppSummary] = {a.id: a for a in FALLBACK_APPS}
        self._resolved_flathub_icons: dict[str, str] = {
            a.id: a.icon_url for a in FALLBACK_APPS if a.icon_url
        }

        self.current_section: NavSection = TOP_SECTIONS[0]
        self.manage_filter: str = "all"
        self.deb_filter: str = "Todos"

        self.explore_popular: list[AppSummary] = list(FALLBACK_APPS[:9])
        self.explore_trending: list[AppSummary] = list(FALLBACK_APPS[5:12])

        self.section_cache: dict[str, tuple[list[AppSummary], int, int]] = {}
        self.section_loading: set[str] = set()
        self.section_boxes: dict[str, Gtk.Box] = {}
        self.section_dirty: set[str] = {s.id for s in (*TOP_SECTIONS, *BOTTOM_SECTIONS)}

        self.search_text = ""
        self.search_results: list[AppSummary] = []
        self.deb_search_results: list[DebPackageInfo] = []
        self.search_loading = False
        self._search_timeout_id: int | None = None

        self.active_detail_app: AppSummary | None = None
        self.active_detail: AppDetail | None = None
        self.active_deb_pkg: DebPackageInfo | None = None
        self.active_source_mode: str = "flatpak"
        self._updating_all = False
        self._updating_apt = False
        self._updating_flatpak = False
        self._updating_ota = False
        self.ota_status: OtaCheckResult | None = None

        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.toast_overlay.set_child(root_box)

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.add_css_class("virtus-search")
        self.search_entry.set_placeholder_text("Procurar jogos, Flatpaks e pacotes .deb")
        self.search_entry.connect("search-changed", self._on_search_changed)

        refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic")
        refresh_btn.add_css_class("virtus-btn-ghost")
        refresh_btn.set_tooltip_text("Atualizar apps instalados e catálogo")
        refresh_btn.connect("clicked", lambda *_: self._refresh_all())

        header = create_virtus_headerbar(
            self,
            title_widget=self.search_entry,
            end_widget=refresh_btn,
        )
        root_box.append(header)

        split_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        split_box.set_vexpand(True)
        root_box.append(split_box)

        self.main_stack = Gtk.Stack()
        self.main_stack.set_hexpand(True)
        self.main_stack.set_vexpand(True)
        self.main_stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.main_stack.set_transition_duration(160)

        self.browse_stack = Gtk.Stack()
        self.browse_stack.set_hexpand(True)
        self.browse_stack.set_vexpand(True)
        self.browse_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.browse_stack.set_transition_duration(110)

        for sec in (*TOP_SECTIONS, *BOTTOM_SECTIONS):
            self._register_browse_page(sec.id)
        self._register_browse_page("search")

        self.search_flathub_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.search_deb_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.section_boxes["search"].append(self.search_flathub_box)
        self.section_boxes["search"].append(self.search_deb_box)

        self.main_stack.add_named(self.browse_stack, "browse")

        self.detail_scroll = Gtk.ScrolledWindow()
        self.detail_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.detail_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        self.detail_box.set_margin_top(20)
        self.detail_box.set_margin_bottom(32)
        self.detail_box.set_margin_start(32)
        self.detail_box.set_margin_end(32)
        self.detail_scroll.set_child(self.detail_box)
        self.main_stack.add_named(self.detail_scroll, "detail")

        sidebar = self._build_sidebar()
        split_box.append(sidebar)
        split_box.append(self.main_stack)

        self._ensure_section_rendered("explore")
        self.browse_stack.set_visible_child_name("explore")

        if not smoke_test:
            self._refresh_all()
            self._load_explore_feed()
            if initial_deb is not None:
                self._open_local_deb_path(initial_deb)
        else:
            self._ensure_section_rendered("deb")
            self.pending_apt_updates = [
                AptUpdateInfo("linux-image-generic", "7.3.0-15", "7.3.0-11", "Kernel & Firmware", True)
            ]
            self.pending_updates = [PendingUpdateInfo("com.valvesoftware.Steam", "Steam", "1.0.0.82")]
            self._ensure_section_rendered("updates")
            self.pending_apt_updates = []
            self.pending_updates = []
            self._open_app_detail(FALLBACK_APPS[0], fetch_remote=False)
            self._open_deb_detail(self.curated_debs[0])
            self.main_stack.set_visible_child_name("browse")
            self.browse_stack.set_visible_child_name("explore")

    def _register_browse_page(self, page_id: str) -> None:
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        box.set_margin_top(22)
        box.set_margin_bottom(30)
        box.set_margin_start(28)
        box.set_margin_end(28)
        sw.set_child(box)
        self.section_boxes[page_id] = box
        self.browse_stack.add_named(sw, page_id)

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
        brand.append(load_brand_logo("virtus-store", 26))
        t = Gtk.Label(label="Virtus Store")
        t.add_css_class("virtus-sidebar-title")
        t.set_xalign(0)
        brand.append(t)
        box.append(brand)

        self.top_nav = Gtk.ListBox()
        self.top_nav.add_css_class("navigation-sidebar")
        self.top_nav.add_css_class("virtus-nav")
        self.top_nav.set_selection_mode(Gtk.SelectionMode.SINGLE)
        first_row: Gtk.ListBoxRow | None = None
        for idx, sec in enumerate(TOP_SECTIONS):
            row = self._make_nav_row(sec)
            self.top_nav.append(row)
            if idx == 0:
                first_row = row
        if first_row is not None:
            self.top_nav.select_row(first_row)
        self.top_nav.connect("row-selected", self._on_top_nav_selected)
        box.append(self.top_nav)

        spacer = Gtk.Box()
        spacer.set_vexpand(True)
        box.append(spacer)

        sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        sep.set_margin_start(14)
        sep.set_margin_end(14)
        sep.set_margin_bottom(4)
        box.append(sep)

        self.bottom_nav = Gtk.ListBox()
        self.bottom_nav.add_css_class("navigation-sidebar")
        self.bottom_nav.add_css_class("virtus-nav")
        self.bottom_nav.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.bottom_nav.set_margin_bottom(10)
        for sec in BOTTOM_SECTIONS:
            row = self._make_nav_row(sec)
            self.bottom_nav.append(row)
        self.bottom_nav.connect("row-selected", self._on_bottom_nav_selected)
        box.append(self.bottom_nav)

        return box

    def _make_nav_row(self, sec: NavSection) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.section = sec  # type: ignore[attr-defined]
        inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        icon = Gtk.Image.new_from_icon_name(sec.icon_name)
        icon.set_pixel_size(16)
        lbl = Gtk.Label(label=sec.label)
        lbl.set_xalign(0)
        lbl.set_hexpand(True)
        inner.append(icon)
        inner.append(lbl)
        row.set_child(inner)
        return row

    def _on_top_nav_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        self.bottom_nav.unselect_all()
        self._select_section(getattr(row, "section"))

    def _on_bottom_nav_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        self.top_nav.unselect_all()
        self._select_section(getattr(row, "section"))

    def _select_section(self, sec: NavSection) -> None:
        self.current_section = sec
        self.main_stack.set_visible_child_name("browse")
        if self.search_text:
            self.search_entry.set_text("")
            self.search_text = ""

        self.browse_stack.set_visible_child_name(sec.id)

        if sec.flathub_kind in ("collection", "category") and sec.id not in self.section_cache:
            self._ensure_section_rendered(sec.id)
            self._load_category_page(sec, reset=True)
        elif sec.id in self.section_dirty:
            self._ensure_section_rendered(sec.id)

        if sec.id == "updates" and not self.smoke_test:
            self._refresh_updates()

    def _jump_to_section(self, section_id: str) -> None:
        for idx, sec in enumerate(TOP_SECTIONS):
            if sec.id == section_id:
                row = self.top_nav.get_row_at_index(idx)
                if row is not None:
                    self.top_nav.select_row(row)
                return

    # ------------------------------------------------------------------ Data Fetching & Pre-warming
    def _refresh_all(self) -> None:
        def on_installed(apps: dict[str, InstalledAppInfo], err: str | None) -> None:
            if err:
                self._show_toast(err)
            self.installed_apps = apps
            self.section_dirty.update({"explore", "manage"})
            self._ensure_section_rendered(self.current_section.id)
            if self.main_stack.get_visible_child_name() == "detail":
                self._render_detail()

        self.backend.list_installed_async(on_installed)
        self._refresh_debs()
        self._refresh_updates()

    def _refresh_debs(self) -> None:
        def on_debs(items: list[DebPackageInfo], _err: str | None) -> None:
            self.curated_debs = items
            self.section_dirty.update({"deb", "manage", "explore"})
            if self.current_section.id in ("deb", "manage", "explore"):
                self._ensure_section_rendered(self.current_section.id)

        self.deb_backend.list_curated_async(on_debs)

    def _refresh_updates(self) -> None:
        def on_flatpak_updates(updates: list[PendingUpdateInfo], _err: str | None) -> None:
            self.pending_updates = updates
            self.section_dirty.add("updates")
            if self.current_section.id == "updates":
                self._ensure_section_rendered("updates")

        def on_apt_updates(updates: list[AptUpdateInfo], _err: str | None) -> None:
            self.pending_apt_updates = updates
            self.section_dirty.add("updates")
            if self.current_section.id == "updates":
                self._ensure_section_rendered("updates")

        self.backend.list_updates_async(on_flatpak_updates)
        self.deb_backend.list_apt_updates_async(on_apt_updates)

        def on_ota(res: OtaCheckResult) -> None:
            self.ota_status = res
            self.section_dirty.add("updates")
            if self.current_section.id == "updates":
                self._ensure_section_rendered("updates")

        check_ota_async(on_ota)

    def _load_explore_feed(self) -> None:
        def on_pop(items: list[AppSummary], _total: int, err: str | None) -> None:
            if not err and items:
                for it in items:
                    self.known_apps[it.id] = it
                    if it.icon_url:
                        self._resolved_flathub_icons[it.id] = it.icon_url
                self.explore_popular = items[:9]
                self.section_dirty.add("explore")
                if self.current_section.id == "explore":
                    self._ensure_section_rendered("explore")
            for sec in TOP_SECTIONS:
                if sec.id in ("games", "trending") and sec.id not in self.section_cache:
                    self._load_category_page(sec, reset=True)

        def on_trend(items: list[AppSummary], _total: int, err: str | None) -> None:
            if not err and items:
                for it in items:
                    self.known_apps[it.id] = it
                    if it.icon_url:
                        self._resolved_flathub_icons[it.id] = it.icon_url
                self.explore_trending = items[:9]
                self.section_dirty.add("explore")
                if self.current_section.id == "explore":
                    self._ensure_section_rendered("explore")

        self.api.fetch_collection_async("popular", 1, 15, on_pop)
        self.api.fetch_collection_async("trending", 1, 12, on_trend)

    def _load_category_page(self, sec: NavSection, reset: bool = False) -> None:
        if sec.id in self.section_loading:
            return
        self.section_loading.add(sec.id)
        cached_items, cached_total, next_page = self.section_cache.get(sec.id, ([], 0, 1))
        target_page = 1 if reset else next_page

        def on_done(items: list[AppSummary], total: int, err: str | None) -> None:
            self.section_loading.discard(sec.id)
            if err:
                if not cached_items:
                    fallback = [
                        a for a in FALLBACK_APPS if sec.flathub_key in a.categories or sec.flathub_kind == "collection"
                    ]
                    self.section_cache[sec.id] = (fallback, len(fallback), 2)
                if self.current_section.id == sec.id:
                    self._show_toast(f"Catálogo offline ({err})")
            else:
                for it in items:
                    self.known_apps[it.id] = it
                    if it.icon_url:
                        self._resolved_flathub_icons[it.id] = it.icon_url
                if reset:
                    merged = items
                else:
                    existing = {a.id for a in cached_items}
                    merged = [*cached_items, *[it for it in items if it.id not in existing]]
                self.section_cache[sec.id] = (merged, total, target_page + 1)

            self.section_dirty.add(sec.id)
            if self.current_section.id == sec.id:
                self._ensure_section_rendered(sec.id)

        if sec.flathub_kind == "collection":
            self.api.fetch_collection_async(sec.flathub_key, target_page, 24, on_done)
        else:
            self.api.fetch_category_async(sec.flathub_key, target_page, 24, on_done)

    # ------------------------------------------------------------------ Search
    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self.search_text = entry.get_text().strip()
        if self._search_timeout_id is not None:
            GLib.source_remove(self._search_timeout_id)
            self._search_timeout_id = None

        if not self.search_text:
            self.search_results = []
            self.deb_search_results = []
            self.search_loading = False
            self.browse_stack.set_visible_child_name(self.current_section.id)
            if self.current_section.id in self.section_dirty:
                self._ensure_section_rendered(self.current_section.id)
            return

        self.main_stack.set_visible_child_name("browse")
        self.browse_stack.set_visible_child_name("search")
        if len(self.search_text) >= 2 and not self.smoke_test:
            self.search_loading = True
            query_snap = self.search_text
            self._search_timeout_id = GLib.timeout_add(
                260,
                lambda: self._trigger_search(query_snap),
            )
        self._render_search_results()

    def _trigger_search(self, query: str) -> bool:
        self._search_timeout_id = None
        if query != self.search_text:
            return False

        def on_flathub(items: list[AppSummary], err: str | None) -> None:
            if query != self.search_text:
                return
            self.search_loading = False
            if not err:
                for it in items:
                    self.known_apps[it.id] = it
                    if it.icon_url:
                        self._resolved_flathub_icons[it.id] = it.icon_url
                self.search_results = items
            self._render_search_flathub()

        def on_apt(items: list[DebPackageInfo], _err: str | None) -> None:
            if query != self.search_text:
                return
            self.deb_search_results = items
            self._render_search_deb()

        self.api.search_async(query, on_flathub)
        self.deb_backend.search_apt_async(query, on_apt)
        return False

    # ------------------------------------------------------------------ Helpers & Icon Resolution
    def _show_toast(self, message: str) -> None:
        toast = Adw.Toast.new(message)
        toast.set_timeout(3)
        self.toast_overlay.add_toast(toast)

    def _clear_box(self, box: Gtk.Box) -> None:
        while True:
            child = box.get_first_child()
            if child is None:
                break
            box.remove(child)

    def _make_icon_picture(
        self,
        icon_url: str,
        size: int = 52,
        icon_name: str = "",
        fallback_title: str = "App",
        accent_color: str = "#3B82F6",
        app_id: str = "",
    ) -> Gtk.Widget:
        if icon_name and resolve_brand_icon_path(icon_name) is not None:
            return load_brand_logo(icon_name, size)
        if app_id and resolve_brand_icon_path(app_id) is not None:
            return load_brand_logo(app_id, size)

        slot = Gtk.Box()
        slot.set_size_request(size, size)
        slot.set_halign(Gtk.Align.CENTER)
        slot.set_valign(Gtk.Align.CENTER)
        slot.append(create_app_monogram(fallback_title, accent_color, size))
        if icon_url and not self.smoke_test:
            self.images.load_into_slot(icon_url, slot, size=size)
        return slot

    def _make_deb_logo_slot(self, pkg: DebPackageInfo, size: int = 52) -> Gtk.Widget:
        """Return a logo container that uses bundled local icon, Flathub URL, or colored monogram."""
        if pkg.icon_name and resolve_brand_icon_path(pkg.icon_name) is not None:
            return load_brand_logo(pkg.icon_name, size)
        if pkg.flathub_id and resolve_brand_icon_path(pkg.flathub_id) is not None:
            return load_brand_logo(pkg.flathub_id, size)

        slot = Gtk.Box()
        slot.set_size_request(size, size)
        slot.set_halign(Gtk.Align.CENTER)
        slot.set_valign(Gtk.Align.CENTER)
        slot.append(create_app_monogram(pkg.name, pkg.accent_color, size))

        cached_url = self._resolved_flathub_icons.get(pkg.flathub_id, "")
        if cached_url and not self.smoke_test:
            self.images.load_into_slot(cached_url, slot, size=size)
            return slot

        if pkg.flathub_id and not self.smoke_test:
            def on_detail(detail: AppDetail | None, _err: str | None) -> None:
                if detail and detail.icon_url:
                    self._resolved_flathub_icons[pkg.flathub_id] = detail.icon_url
                    if slot.get_parent() is not None:
                        self.images.load_into_slot(detail.icon_url, slot, size=size)

            self.api.fetch_detail_async(pkg.flathub_id, None, on_detail)

        return slot

    def _build_3col_grid(self, apps: list[AppSummary]) -> Gtk.Grid:
        grid = Gtk.Grid()
        grid.set_column_homogeneous(True)
        grid.set_column_spacing(12)
        grid.set_row_spacing(12)
        for idx, app in enumerate(apps):
            grid.attach(self._build_app_card(app), idx % 3, idx // 3, 1, 1)
        return grid

    def _build_deb_3col_grid(self, pkgs: list[DebPackageInfo]) -> Gtk.Grid:
        grid = Gtk.Grid()
        grid.set_column_homogeneous(True)
        grid.set_column_spacing(12)
        grid.set_row_spacing(12)
        for idx, pkg in enumerate(pkgs):
            grid.attach(self._build_deb_card(pkg), idx % 3, idx // 3, 1, 1)
        return grid

    def _build_app_card(self, app: AppSummary) -> Gtk.Widget:
        btn = Gtk.Button()
        btn.add_css_class("app-card")
        btn.connect("clicked", lambda *_, a=app: self._open_app_detail(a))

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        row.set_valign(Gtk.Align.CENTER)

        logo_wrap = Gtk.Box()
        logo_wrap.set_size_request(52, 52)
        logo_wrap.set_valign(Gtk.Align.CENTER)
        logo_wrap.set_halign(Gtk.Align.CENTER)
        logo_wrap.append(self._make_icon_picture(app.icon_url, size=52, fallback_title=app.name, app_id=app.id))

        meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        meta.set_hexpand(True)

        title = Gtk.Label(label=app.name)
        title.add_css_class("app-card-title")
        title.set_xalign(0)
        title.set_ellipsize(3)

        dev_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        dev = Gtk.Label(label=app.developer)
        dev.add_css_class("app-card-dev")
        dev.set_xalign(0)
        dev.set_ellipsize(3)
        dev_row.append(dev)
        if app.verified:
            chk = Gtk.Label(label="✓")
            chk.add_css_class("verified-badge")
            chk.set_tooltip_text("Publicador verificado")
            dev_row.append(chk)

        if app.id in self.installed_apps:
            inst_pill = Gtk.Label(label="Instalado")
            inst_pill.add_css_class("status-pill-ok")
            dev_row.append(inst_pill)

        summary = Gtk.Label(label=app.summary)
        summary.add_css_class("app-card-summary")
        summary.set_xalign(0)
        summary.set_wrap(True)
        summary.set_lines(2)
        summary.set_ellipsize(3)

        meta.append(title)
        meta.append(dev_row)
        meta.append(summary)

        row.append(logo_wrap)
        row.append(meta)
        btn.set_child(row)
        return btn

    def _build_deb_card(self, pkg: DebPackageInfo) -> Gtk.Widget:
        btn = Gtk.Button()
        btn.add_css_class("app-card")
        btn.connect("clicked", lambda *_, p=pkg: self._open_deb_detail(p))

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        row.set_valign(Gtk.Align.CENTER)

        logo_wrap = Gtk.Box()
        logo_wrap.set_size_request(52, 52)
        logo_wrap.set_valign(Gtk.Align.CENTER)
        logo_wrap.set_halign(Gtk.Align.CENTER)
        logo_wrap.append(self._make_deb_logo_slot(pkg, size=52))

        meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        meta.set_hexpand(True)

        title = Gtk.Label(label=pkg.name)
        title.add_css_class("app-card-title")
        title.set_xalign(0)
        title.set_ellipsize(3)

        pub_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        pub_lbl = Gtk.Label(label=pkg.publisher)
        pub_lbl.add_css_class("app-card-dev")
        pub_lbl.set_xalign(0)
        pub_lbl.set_ellipsize(3)
        pub_row.append(pub_lbl)

        chk = Gtk.Label(label="✓")
        chk.add_css_class("verified-badge")
        pub_row.append(chk)

        if pkg.installed:
            inst = Gtk.Label(label="Instalado")
            inst.add_css_class("status-pill-ok")
            pub_row.append(inst)

        summary = Gtk.Label(label=pkg.summary)
        summary.add_css_class("app-card-summary")
        summary.set_xalign(0)
        summary.set_wrap(True)
        summary.set_lines(2)
        summary.set_ellipsize(3)

        meta.append(title)
        meta.append(pub_row)
        meta.append(summary)

        row.append(logo_wrap)
        row.append(meta)
        btn.set_child(row)
        return btn

    # ------------------------------------------------------------------ Section Renderers
    def _ensure_section_rendered(self, sec_id: str) -> None:
        if sec_id not in self.section_dirty:
            return
        self.section_dirty.discard(sec_id)

        box = self.section_boxes.get(sec_id)
        if box is None:
            return
        self._clear_box(box)

        if sec_id == "explore":
            self._render_explore_into(box)
        elif sec_id == "deb":
            self._render_deb_into(box)
        elif sec_id == "manage":
            self._render_manage_into(box)
        elif sec_id == "updates":
            self._render_updates_into(box)
        elif sec_id == "about":
            self._render_about_into(box)
        else:
            sec = next((s for s in TOP_SECTIONS if s.id == sec_id), None)
            if sec is not None:
                self._render_category_into(box, sec)

    def _find_luxmc(self) -> DebPackageInfo:
        for d in self.curated_debs:
            if d.pkg_name == "luxmc":
                return d
        return self.deb_backend.get_curated_fallback()[0]

    def _open_any_featured(self, app_id: str) -> None:
        if app_id == "luxmc":
            self._open_deb_detail(self._find_luxmc())
            return
        app_info = self.known_apps.get(app_id) or FALLBACK_BY_ID.get(app_id)
        if app_info is not None:
            self._open_app_detail(app_info)

    def _render_explore_into(self, box: Gtk.Box) -> None:
        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        hero.add_css_class("virtus-store-hero")

        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        left.set_hexpand(True)
        left.set_valign(Gtk.Align.CENTER)

        h_title = Gtk.Label(label="Jogos & Apps em Destaque no Virtus OS")
        h_title.add_css_class("virtus-store-hero-title")
        h_title.set_xalign(0)
        h_title.set_wrap(True)

        h_sub = Gtk.Label(
            label="Instale via Flathub ou pacotes .deb nativos — incluindo Steam, Luxmc e Sober em 1 clique."
        )
        h_sub.add_css_class("virtus-store-hero-subtitle")
        h_sub.set_xalign(0)
        h_sub.set_wrap(True)

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        discover_btn = Gtk.Button(label="Descobrir jogos")
        discover_btn.add_css_class("hero-outline-btn")
        discover_btn.connect("clicked", lambda *_: self._jump_to_section("games"))
        deb_btn = Gtk.Button(label="Pacotes .deb")
        deb_btn.add_css_class("hero-outline-btn")
        deb_btn.connect("clicked", lambda *_: self._jump_to_section("deb"))
        btn_row.append(discover_btn)
        btn_row.append(deb_btn)

        left.append(h_title)
        left.append(h_sub)
        left.append(btn_row)

        tiles_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        tiles_box.set_valign(Gtk.Align.CENTER)
        for app_id in HERO_LOGO_IDS:
            tile_btn = Gtk.Button()
            tile_btn.add_css_class("hero-icon-tile")
            if app_id == "luxmc":
                tile_btn.set_tooltip_text("Luxmc (Minecraft)")
                tile_btn.set_child(load_brand_logo("luxmc", 50))
            else:
                app_info = self.known_apps.get(app_id) or FALLBACK_BY_ID.get(app_id)
                if app_info is not None:
                    tile_btn.set_tooltip_text(app_info.name)
                    tile_btn.set_child(self._make_icon_picture(app_info.icon_url, size=50, fallback_title=app_info.name, app_id=app_info.id))
            tile_btn.connect("clicked", lambda *_, aid=app_id: self._open_any_featured(aid))
            tiles_box.append(tile_btn)

        hero.append(left)
        hero.append(tiles_box)
        box.append(hero)

        pop_header = Gtk.Label(label="Populares no Flathub")
        pop_header.add_css_class("section-heading")
        pop_header.set_xalign(0)
        box.append(pop_header)
        box.append(self._build_3col_grid(self.explore_popular[:9]))

        night_header = Gtk.Label(label="Tudo para a sua noite de Jogo")
        night_header.add_css_class("section-heading")
        night_header.set_xalign(0)
        box.append(night_header)

        night_grid = Gtk.Grid()
        night_grid.set_column_homogeneous(True)
        night_grid.set_column_spacing(14)
        for col_idx, (app_id, title_txt, sub_txt) in enumerate(GAME_NIGHT_IDS):
            night_grid.attach(self._build_showcase_card(app_id, title_txt, sub_txt), col_idx, 0, 1, 1)
        box.append(night_grid)

        trend_header = Gtk.Label(label="Em Alta no Flathub")
        trend_header.add_css_class("section-heading")
        trend_header.set_xalign(0)
        box.append(trend_header)
        box.append(self._build_3col_grid(self.explore_trending[:9]))

    def _build_showcase_card(self, app_id: str, title_txt: str, sub_txt: str) -> Gtk.Widget:
        btn = Gtk.Button()
        btn.add_css_class("showcase-card")
        btn.set_overflow(Gtk.Overflow.HIDDEN)
        btn.set_size_request(-1, 195)

        overlay = Gtk.Overlay()
        overlay.set_size_request(-1, 195)

        pic = Gtk.Picture()
        pic.set_size_request(-1, 195)
        pic.set_content_fit(Gtk.ContentFit.COVER)
        pic.set_can_shrink(True)
        overlay.set_child(pic)

        if app_id == "luxmc":
            asset = resolve_asset_path("luxmc-showcase.jpg")
            if asset is not None and not self.smoke_test:
                try:
                    pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(asset), 640, 360, True)
                    pic.set_paintable(Gdk.Texture.new_for_pixbuf(pix))
                except Exception:
                    pass
        elif not self.smoke_test:
            app_summary = self.known_apps.get(app_id) or FALLBACK_BY_ID.get(app_id)

            def on_detail(detail: AppDetail | None, _err: str | None) -> None:
                if detail and detail.screenshots:
                    self.images.load_into_picture(detail.screenshots[0], pic, width=480, height=270)

            self.api.fetch_detail_async(app_id, app_summary, on_detail)

        caption = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        caption.add_css_class("showcase-caption-bar")
        caption.set_valign(Gtk.Align.END)
        t = Gtk.Label(label=title_txt)
        t.add_css_class("showcase-title")
        t.set_xalign(0)
        s = Gtk.Label(label=sub_txt)
        s.add_css_class("showcase-sub")
        s.set_xalign(0)
        caption.append(t)
        caption.append(s)
        overlay.add_overlay(caption)

        btn.set_child(overlay)
        btn.connect("clicked", lambda *_, aid=app_id: self._open_any_featured(aid))
        return btn

    def _render_deb_into(self, box: Gtk.Box) -> None:
        local_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        local_card.add_css_class("virtus-card")

        icon = Gtk.Image.new_from_icon_name("package-x-generic-symbolic")
        icon.set_pixel_size(32)
        local_card.append(icon)

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        info.set_hexpand(True)
        t = Gtk.Label(label="Instalar Arquivo .deb Local")
        t.add_css_class("virtus-card-title")
        t.set_xalign(0)
        d = Gtk.Label(
            label="Baixou um instalador .deb (Discord, Chrome, Luxmc, drivers)? Escolha o arquivo para inspecionar e instalar com dependências."
        )
        d.add_css_class("virtus-card-desc")
        d.set_xalign(0)
        d.set_wrap(True)
        info.append(t)
        info.append(d)
        local_card.append(info)

        pick_btn = Gtk.Button(label="Abrir arquivo .deb...")
        pick_btn.add_css_class("virtus-btn-primary")
        pick_btn.set_valign(Gtk.Align.CENTER)
        pick_btn.connect("clicked", lambda *_: self._choose_local_deb())
        local_card.append(pick_btn)
        box.append(local_card)

        # Category Filter Strip for 42+ Native .deb Apps
        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        h = Gtk.Label(label=f"Pacotes Nativos ({len(self.curated_debs)} apps disponíveis)")
        h.add_css_class("section-heading")
        h.set_xalign(0)
        h.set_hexpand(True)
        header_row.append(h)
        box.append(header_row)

        cat_scroll = Gtk.ScrolledWindow()
        cat_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        track = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        track.add_css_class("segmented-track")
        for cat in DEB_CATEGORIES:
            b = Gtk.Button(label=cat)
            b.add_css_class("segmented-btn-active" if self.deb_filter == cat else "segmented-btn")
            b.connect(
                "clicked",
                lambda *_, c=cat: (
                    setattr(self, "deb_filter", c),
                    self.section_dirty.add("deb"),
                    self._ensure_section_rendered("deb"),
                ),
            )
            track.append(b)
        cat_scroll.set_child(track)
        box.append(cat_scroll)

        filtered = (
            self.curated_debs
            if self.deb_filter == "Todos"
            else [p for p in self.curated_debs if p.section == self.deb_filter]
        )
        box.append(self._build_deb_3col_grid(filtered))

    def _choose_local_deb(self) -> None:
        dialog = Gtk.FileDialog()
        dialog.set_title("Selecionar pacote .deb")

        deb_filter = Gtk.FileFilter()
        deb_filter.set_name("Pacotes Debian (*.deb)")
        deb_filter.add_pattern("*.deb")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(deb_filter)
        dialog.set_filters(filters)

        def on_selected(dlg: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                gfile = dlg.open_finish(res)
                if gfile is not None and gfile.get_path():
                    self._open_local_deb_path(Path(gfile.get_path()))
            except Exception:
                pass

        dialog.open(self, None, on_selected)

    def _open_local_deb_path(self, path: Path) -> None:
        pkg = self.deb_backend.inspect_local_deb(path)
        if pkg is None:
            self._show_toast(f"Não foi possível ler o arquivo .deb: {path.name}")
            return
        self._open_deb_detail(pkg)

    def _render_category_into(self, box: Gtk.Box, sec: NavSection) -> None:
        items, total, _next_p = self.section_cache.get(sec.id, ([], 0, 1))
        loading = sec.id in self.section_loading

        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        h = Gtk.Label(label=sec.label)
        h.add_css_class("section-heading")
        h.set_xalign(0)
        h.set_hexpand(True)
        header_row.append(h)

        if total > 0:
            cnt = Gtk.Label(label=f"{total} apps no Flathub")
            cnt.add_css_class("virtus-tag")
            header_row.append(cnt)
        box.append(header_row)

        if items:
            box.append(self._build_3col_grid(items))
        elif loading:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            sp = Gtk.Spinner()
            sp.start()
            row.append(sp)
            row.append(Gtk.Label(label="Carregando catálogo oficial do Flathub..."))
            box.append(row)

        if items and len(items) < total:
            more_btn = Gtk.Button(
                label="Carregando..." if loading else "Carregar mais aplicativos"
            )
            more_btn.add_css_class("virtus-btn-ghost")
            more_btn.set_halign(Gtk.Align.CENTER)
            more_btn.set_sensitive(not loading)
            more_btn.connect("clicked", lambda *_, s=sec: self._load_category_page(s, reset=False))
            box.append(more_btn)

    def _render_search_results(self) -> None:
        self._render_search_flathub()
        self._render_search_deb()

    def _render_search_flathub(self) -> None:
        self._clear_box(self.search_flathub_box)

        q = self.search_text.lower()
        local_matches = [
            a
            for a in self.known_apps.values()
            if q in a.name.lower() or q in a.summary.lower() or q in a.developer.lower()
        ]
        merged: list[AppSummary] = []
        seen: set[str] = set()
        for app in [*self.search_results, *local_matches]:
            if app.id not in seen:
                seen.add(app.id)
                merged.append(app)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        h = Gtk.Label(label=f'Flathub para "{self.search_text}"')
        h.add_css_class("section-heading")
        h.set_xalign(0)
        h.set_hexpand(True)
        header.append(h)
        if self.search_loading:
            sp = Gtk.Spinner()
            sp.start()
            header.append(sp)
        self.search_flathub_box.append(header)

        if merged:
            self.search_flathub_box.append(self._build_3col_grid(merged[:21]))
        elif not self.search_loading:
            empty = Gtk.Label(label="Nenhum Flatpak encontrado para esta busca.")
            empty.add_css_class("muted-text")
            empty.set_xalign(0)
            self.search_flathub_box.append(empty)

    def _render_search_deb(self) -> None:
        self._clear_box(self.search_deb_box)

        q = self.search_text.lower()
        local_debs = [
            d for d in self.curated_debs if q in d.pkg_name.lower() or q in d.name.lower()
        ]
        merged_debs: list[DebPackageInfo] = []
        seen_debs: set[str] = set()
        for d in [*local_debs, *self.deb_search_results]:
            if d.pkg_name not in seen_debs:
                seen_debs.add(d.pkg_name)
                merged_debs.append(d)

        if merged_debs:
            dh = Gtk.Label(label=f'Pacotes .deb para "{self.search_text}"')
            dh.add_css_class("section-heading")
            dh.set_xalign(0)
            self.search_deb_box.append(dh)
            self.search_deb_box.append(self._build_deb_3col_grid(merged_debs[:12]))

    def _render_manage_into(self, box: Gtk.Box) -> None:
        installed_debs = [d for d in self.curated_debs if d.installed]
        total = len(self.installed_apps) + len(installed_debs)

        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        h = Gtk.Label(label=f"Aplicativos Instalados ({total})")
        h.add_css_class("section-heading")
        h.set_xalign(0)
        h.set_hexpand(True)
        head.append(h)

        track = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        track.add_css_class("segmented-track")
        for key, label in (("all", "Todos"), ("flatpak", "Flatpak"), ("deb", "Nativos (.deb)")):
            btn = Gtk.Button(label=label)
            btn.add_css_class("segmented-btn-active" if self.manage_filter == key else "segmented-btn")
            btn.connect(
                "clicked",
                lambda *_, k=key: (
                    setattr(self, "manage_filter", k),
                    self.section_dirty.add("manage"),
                    self._ensure_section_rendered("manage"),
                ),
            )
            track.append(btn)
        head.append(track)
        box.append(head)

        if total == 0:
            empty = Gtk.Label(label="Nenhum aplicativo gerenciado instalado ainda.")
            empty.add_css_class("muted-text")
            empty.set_xalign(0)
            box.append(empty)
            return

        if self.manage_filter in ("all", "flatpak"):
            for info in sorted(self.installed_apps.values(), key=lambda x: x.name.lower()):
                summary_obj = self.known_apps.get(info.id) or AppSummary(
                    id=info.id,
                    name=info.name,
                    summary=f"Versão {info.version}" if info.version else info.id,
                    developer="Flatpak",
                    icon_url=self._resolved_flathub_icons.get(info.id, ""),
                    verified=False,
                )
                card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
                card.add_css_class("virtus-card")
                card.append(self._make_icon_picture(summary_obj.icon_url, size=44, fallback_title=info.name, app_id=info.id))

                meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                meta.set_hexpand(True)
                t_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                t = Gtk.Label(label=info.name)
                t.add_css_class("virtus-card-title")
                fp_pill = Gtk.Label(label="Flatpak")
                fp_pill.add_css_class("source-pill-flatpak")
                t_row.append(t)
                t_row.append(fp_pill)

                sub = Gtk.Label(label=f"{info.id} • {info.version or 'Flathub'}")
                sub.add_css_class("virtus-card-desc")
                sub.set_xalign(0)
                meta.append(t_row)
                meta.append(sub)
                card.append(meta)

                detail_btn = Gtk.Button(label="Detalhes")
                detail_btn.add_css_class("virtus-btn-ghost")
                detail_btn.connect("clicked", lambda *_, a=summary_obj: self._open_app_detail(a))

                open_btn = Gtk.Button(label="▶ Abrir")
                open_btn.add_css_class("virtus-btn-launch")
                open_btn.connect("clicked", lambda *_, aid=info.id: self._launch(aid))

                rm_btn = Gtk.Button(icon_name="user-trash-symbolic")
                rm_btn.add_css_class("virtus-btn-danger-ghost")
                rm_btn.set_tooltip_text(f"Remover {info.name}")
                rm_btn.connect("clicked", lambda *_, aid=info.id, nm=info.name: self._uninstall_flatpak(aid, nm))

                card.append(detail_btn)
                card.append(open_btn)
                card.append(rm_btn)
                box.append(card)

        if self.manage_filter in ("all", "deb"):
            for pkg in installed_debs:
                card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
                card.add_css_class("virtus-card")
                card.append(self._make_deb_logo_slot(pkg, size=44))

                meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                meta.set_hexpand(True)
                t_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                t = Gtk.Label(label=pkg.name)
                t.add_css_class("virtus-card-title")
                deb_pill = Gtk.Label(label=".deb")
                deb_pill.add_css_class("source-pill-deb")
                t_row.append(t)
                t_row.append(deb_pill)

                sub = Gtk.Label(label=f"{pkg.pkg_name} • {pkg.version}")
                sub.add_css_class("virtus-card-desc")
                sub.set_xalign(0)
                meta.append(t_row)
                meta.append(sub)
                card.append(meta)

                detail_btn = Gtk.Button(label="Detalhes")
                detail_btn.add_css_class("virtus-btn-ghost")
                detail_btn.connect("clicked", lambda *_, p=pkg: self._open_deb_detail(p))

                card.append(detail_btn)
                if pkg.launch_bin:
                    open_btn = Gtk.Button(label="▶ Abrir")
                    open_btn.add_css_class("virtus-btn-launch")
                    open_btn.connect("clicked", lambda *_, p=pkg: self._launch_deb(p))
                    card.append(open_btn)

                rm_btn = Gtk.Button(icon_name="user-trash-symbolic")
                rm_btn.add_css_class("virtus-btn-danger-ghost")
                rm_btn.set_tooltip_text(f"Remover {pkg.pkg_name}")
                rm_btn.connect("clicked", lambda *_, pn=pkg.pkg_name: self._remove_deb(pn))

                card.append(rm_btn)
                box.append(card)

    def _build_apt_update_card(self, u: AptUpdateInfo) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        card.add_css_class("virtus-card")

        meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        meta.set_hexpand(True)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        t = Gtk.Label(label=u.pkg_name, xalign=0)
        t.add_css_class("virtus-card-title")
        tag = Gtk.Label(label=u.category)
        tag.add_css_class("status-pill-ok" if u.is_security or u.category == "Kernel & Firmware" else "virtus-tag")
        top.append(t)
        top.append(tag)

        d = Gtk.Label(label=f"{u.old_version} → {u.new_version}", xalign=0)
        d.add_css_class("virtus-card-desc")
        d.set_ellipsize(3)

        meta.append(top)
        meta.append(d)
        card.append(meta)
        return card

    def _render_updates_into(self, box: Gtk.Box) -> None:
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        h = Gtk.Label(label="Central de Atualizações", xalign=0)
        h.add_css_class("section-heading")
        h.set_hexpand(True)
        header.append(h)

        is_busy = self._updating_all or self._updating_apt or self._updating_flatpak
        chk_btn = Gtk.Button(label="Verificar")
        chk_btn.add_css_class("virtus-btn-ghost")
        chk_btn.set_sensitive(not is_busy)
        chk_btn.connect("clicked", lambda *_: self._refresh_updates())
        header.append(chk_btn)

        has_any = bool(self.pending_updates or self.pending_apt_updates)
        if has_any:
            upd_btn = Gtk.Button(label="Atualizando..." if is_busy else "Atualizar Tudo")
            upd_btn.add_css_class("virtus-btn-primary")
            upd_btn.set_sensitive(not is_busy)
            upd_btn.connect("clicked", lambda *_: self._run_update_all())
            header.append(upd_btn)

        box.append(header)

        if not has_any:
            ok_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            ok_card.add_css_class("virtus-card")
            ok_card.append(Gtk.Image.new_from_icon_name("emblem-ok-symbolic"))
            lbl = Gtk.Label(
                label="Tudo atualizado! Sistema (Kernel, Drivers e .deb) e aplicativos Flathub estão na versão mais recente.",
                xalign=0,
            )
            lbl.add_css_class("virtus-card-title")
            lbl.set_wrap(True)
            ok_card.append(lbl)
            box.append(ok_card)

        # Bloco 1: Sistema, Kernel, Drivers & Brave (APT / .deb)
        if self.pending_apt_updates:
            sys_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            sys_hdr.set_margin_top(6)
            sh = Gtk.Label(label=f"Sistema, Kernel & Drivers ({len(self.pending_apt_updates)})", xalign=0)
            sh.add_css_class("virtus-card-title")
            sh.set_hexpand(True)
            sys_btn = Gtk.Button(label="Atualizando..." if self._updating_apt else "Atualizar Sistema")
            sys_btn.add_css_class("virtus-btn-ghost")
            sys_btn.set_sensitive(not is_busy)
            sys_btn.connect("clicked", lambda *_: self._run_apt_upgrade())
            sys_hdr.append(sh)
            sys_hdr.append(sys_btn)
            box.append(sys_hdr)

            head_items = self.pending_apt_updates[:10]
            rest_items = self.pending_apt_updates[10:]
            for u in head_items:
                box.append(self._build_apt_update_card(u))

            if rest_items:
                exp = Gtk.Expander(label=f"Ver mais {len(rest_items)} pacotes do sistema (.deb)")
                rest_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                rest_box.set_margin_top(8)
                for u in rest_items:
                    rest_box.append(self._build_apt_update_card(u))
                exp.set_child(rest_box)
                box.append(exp)

        # Bloco 2: Jogos & Aplicativos Flathub
        if self.pending_updates:
            fp_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            fp_hdr.set_margin_top(6)
            fh = Gtk.Label(label=f"Jogos & Aplicativos Flathub ({len(self.pending_updates)})", xalign=0)
            fh.add_css_class("virtus-card-title")
            fh.set_hexpand(True)
            fp_btn = Gtk.Button(label="Atualizando..." if self._updating_flatpak else "Atualizar Flatpaks")
            fp_btn.add_css_class("virtus-btn-ghost")
            fp_btn.set_sensitive(not is_busy)
            fp_btn.connect("clicked", lambda *_: self._run_flatpak_updates())
            fp_hdr.append(fh)
            fp_hdr.append(fp_btn)
            box.append(fp_hdr)

            for u in self.pending_updates:
                card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
                card.add_css_class("virtus-card")
                meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                meta.set_hexpand(True)
                t = Gtk.Label(label=u.name, xalign=0)
                t.add_css_class("virtus-card-title")
                d = Gtk.Label(label=f"{u.id} → {u.version}", xalign=0)
                d.add_css_class("virtus-card-desc")
                meta.append(t)
                meta.append(d)
                card.append(meta)
                box.append(card)

        # Bloco 3: Canal Oficial Virtus OS (OTA GitHub predabr/Virtus-Os)
        ota_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        ota_card.add_css_class("virtus-card")
        ota_card.set_margin_top(8)
        ota_card.append(load_brand_logo("virtus-os", 40))

        ota_txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        ota_txt.set_hexpand(True)

        if self.ota_status is not None:
            ota_title_str = self.ota_status.title
            ota_desc_str = self.ota_status.detail
            pill_lbl = (
                "Nova Versão"
                if self.ota_status.update_available
                else ("Atualizado ✓" if self.ota_status.status == "up_to_date" else "GitHub OTA")
            )
            pill_cls = (
                "status-pill-ok"
                if self.ota_status.update_available or self.ota_status.status == "up_to_date"
                else "virtus-tag"
            )
        else:
            ota_title_str = f"Virtus OS {get_local_version()} • Canal GitHub"
            ota_desc_str = "Repositório oficial: github.com/predabr/Virtus-Os"
            pill_lbl = "Pronto"
            pill_cls = "virtus-tag"

        ot_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ot1 = Gtk.Label(label=ota_title_str, xalign=0)
        ot1.add_css_class("virtus-card-title")
        ot_pill = Gtk.Label(label=pill_lbl)
        ot_pill.add_css_class(pill_cls)
        ot_top.append(ot1)
        ot_top.append(ot_pill)

        ot2 = Gtk.Label(label=ota_desc_str, xalign=0)
        ot2.add_css_class("virtus-card-desc")
        ot2.set_wrap(True)
        ota_txt.append(ot_top)
        ota_txt.append(ot2)
        ota_card.append(ota_txt)

        if self.ota_status and self.ota_status.update_available:
            ota_btn = Gtk.Button(label="Atualizando..." if self._updating_ota else "Atualizar Virtus OS")
            ota_btn.add_css_class("virtus-btn-primary")
            ota_btn.set_valign(Gtk.Align.CENTER)
            ota_btn.set_sensitive(not is_busy and not self._updating_ota)
            ota_btn.connect("clicked", lambda *_: self._run_ota_update())
            ota_card.append(ota_btn)
        else:
            ota_chk = Gtk.Button(label="Verificar OTA")
            ota_chk.add_css_class("virtus-btn-ghost")
            ota_chk.set_valign(Gtk.Align.CENTER)
            ota_chk.connect("clicked", lambda *_: self._check_ota_now())
            ota_card.append(ota_chk)

        box.append(ota_card)

    def _render_about_into(self, box: Gtk.Box) -> None:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        card.add_css_class("virtus-card")

        logos = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        logos.set_valign(Gtk.Align.CENTER)
        logos.append(load_brand_logo("virtus-store", 64))
        logos.append(load_brand_logo("virtus-os", 64))

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        text_box.set_valign(Gtk.Align.CENTER)
        t = Gtk.Label(label="Virtus Store 0.5")
        t.add_css_class("detail-title")
        t.set_xalign(0)
        sub = Gtk.Label(label="Loja oficial do Virtus OS • Flathub + 42+ Pacotes .deb + Luxmc")
        sub.add_css_class("virtus-card-tagline")
        sub.set_xalign(0)
        text_box.append(t)
        text_box.append(sub)
        logos.append(text_box)

        d = Gtk.Label(
            label="Instale jogos, launchers (como Steam e Luxmc), emuladores e mais de 40 pacotes .deb nativos sem Snap, com navegação instantânea e suporte a arquivos .deb locais."
        )
        d.add_css_class("detail-description")
        d.set_xalign(0)
        d.set_wrap(True)

        card.append(logos)
        card.append(d)
        box.append(card)

    # ------------------------------------------------------------------ Detail View
    def _open_app_detail(self, app: AppSummary, fetch_remote: bool = True) -> None:
        self.active_detail_app = app
        self.active_source_mode = "flatpak"
        deb_pkg_name = FLATPAK_TO_DEB_MAP.get(app.id)
        if deb_pkg_name:
            self.active_deb_pkg = (
                self.deb_backend.get_package_info_sync(deb_pkg_name)
                if not self.smoke_test
                else next((d for d in self.curated_debs if d.pkg_name == deb_pkg_name), None)
            )
        else:
            self.active_deb_pkg = None

        self.active_detail = AppDetail(
            id=app.id,
            name=app.name,
            summary=app.summary,
            description=app.summary,
            developer=app.developer,
            icon_url=app.icon_url,
            verified=app.verified,
            license="Open Source / Flathub",
            version="",
            screenshots=(),
            categories=app.categories,
            homepage=f"https://flathub.org/apps/{app.id}",
        )
        self._render_detail()
        self.main_stack.set_visible_child_name("detail")

        if fetch_remote and not self.smoke_test:
            def on_detail(detail: AppDetail | None, _err: str | None) -> None:
                if detail is not None and self.active_detail_app and self.active_detail_app.id == detail.id:
                    self.active_detail = detail
                    self._render_detail()

            self.api.fetch_detail_async(app.id, app, on_detail)

    def _open_deb_detail(self, pkg: DebPackageInfo) -> None:
        self.active_detail_app = None
        self.active_detail = None
        self.active_deb_pkg = pkg
        self.active_source_mode = "deb"
        self._render_detail()
        self.main_stack.set_visible_child_name("detail")

    def _render_detail(self) -> None:
        self._clear_box(self.detail_box)

        back_btn = Gtk.Button(label="← Voltar")
        back_btn.add_css_class("virtus-btn-ghost")
        back_btn.set_halign(Gtk.Align.START)
        back_btn.connect("clicked", lambda *_: self.main_stack.set_visible_child_name("browse"))

        top_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        top_bar.append(back_btn)

        if self.active_detail is not None and self.active_deb_pkg is not None:
            spacer = Gtk.Box()
            spacer.set_hexpand(True)
            top_bar.append(spacer)

            fmt_lbl = Gtk.Label(label="Formato:")
            fmt_lbl.add_css_class("muted-text")
            top_bar.append(fmt_lbl)

            track = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
            track.add_css_class("segmented-track")
            for mode, txt in (("flatpak", "Flatpak (Flathub)"), ("deb", f"Pacote .deb ({self.active_deb_pkg.pkg_name})")):
                s_btn = Gtk.Button(label=txt)
                s_btn.add_css_class("segmented-btn-active" if self.active_source_mode == mode else "segmented-btn")
                s_btn.connect("clicked", lambda *_, m=mode: (setattr(self, "active_source_mode", m), self._render_detail()))
                track.append(s_btn)
            top_bar.append(track)

        self.detail_box.append(top_bar)

        if self.active_source_mode == "deb" or self.active_detail is None:
            self._render_deb_detail_body()
        else:
            self._render_flatpak_detail_body()

    def _render_flatpak_detail_body(self) -> None:
        detail = self.active_detail
        if detail is None:
            return

        header_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        header_card.add_css_class("virtus-card")
        header_card.append(self._make_icon_picture(detail.icon_url, size=84, fallback_title=detail.name, app_id=detail.id))

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        info.set_hexpand(True)

        title = Gtk.Label(label=detail.name)
        title.add_css_class("detail-title")
        title.set_xalign(0)

        dev_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        dev = Gtk.Label(label=detail.developer)
        dev.add_css_class("virtus-card-tagline")
        dev_row.append(dev)
        if detail.verified:
            ver = Gtk.Label(label="✓ Verificado")
            ver.add_css_class("status-pill-ok")
            dev_row.append(ver)
        fp_pill = Gtk.Label(label="Flatpak")
        fp_pill.add_css_class("source-pill-flatpak")
        dev_row.append(fp_pill)

        summary = Gtk.Label(label=detail.summary)
        summary.add_css_class("virtus-card-desc")
        summary.set_xalign(0)
        summary.set_wrap(True)

        info.append(title)
        info.append(dev_row)
        info.append(summary)
        header_card.append(info)

        act_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        act_box.set_valign(Gtk.Align.CENTER)
        is_installed = detail.id in self.installed_apps
        is_busy = detail.id in self.busy_ids

        if is_busy:
            busy_btn = Gtk.Button()
            busy_btn.add_css_class("virtus-btn-ghost")
            busy_btn.set_sensitive(False)
            sp = Gtk.Spinner()
            sp.start()
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            inner.append(sp)
            inner.append(Gtk.Label(label="Processando..."))
            busy_btn.set_child(inner)
            act_box.append(busy_btn)
        elif is_installed:
            open_btn = Gtk.Button(label="▶ Abrir")
            open_btn.add_css_class("virtus-btn-launch")
            open_btn.connect("clicked", lambda *_, aid=detail.id: self._launch(aid))
            rm_btn = Gtk.Button(label="Remover")
            rm_btn.add_css_class("virtus-btn-danger-ghost")
            rm_btn.connect("clicked", lambda *_, aid=detail.id, nm=detail.name: self._uninstall_flatpak(aid, nm))
            act_box.append(open_btn)
            act_box.append(rm_btn)
        else:
            inst_btn = Gtk.Button(label="Instalar Flatpak")
            inst_btn.add_css_class("virtus-btn-primary")
            inst_btn.set_sensitive(self.backend.available)
            inst_btn.connect("clicked", lambda *_, aid=detail.id, nm=detail.name: self._install_flatpak(aid, nm))
            act_box.append(inst_btn)

        header_card.append(act_box)
        self.detail_box.append(header_card)

        if detail.screenshots:
            s_lbl = Gtk.Label(label="Capturas de Tela")
            s_lbl.add_css_class("section-heading")
            s_lbl.set_xalign(0)
            self.detail_box.append(s_lbl)

            gal_scroll = Gtk.ScrolledWindow()
            gal_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
            gal_scroll.set_min_content_height(220)
            gal_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            for shot_url in detail.screenshots[:4]:
                frame = Gtk.Box()
                frame.add_css_class("screenshot-frame")
                frame.set_overflow(Gtk.Overflow.HIDDEN)
                pic = Gtk.Picture()
                pic.set_size_request(360, 210)
                pic.set_content_fit(Gtk.ContentFit.CONTAIN)
                pic.set_can_shrink(True)
                if not self.smoke_test:
                    self.images.load_into_picture(shot_url, pic, width=540, height=320)
                frame.append(pic)
                gal_row.append(frame)
            gal_scroll.set_child(gal_row)
            self.detail_box.append(gal_scroll)

        desc_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        desc_card.add_css_class("virtus-card")
        d_heading = Gtk.Label(label="Sobre este aplicativo")
        d_heading.add_css_class("section-heading")
        d_heading.set_xalign(0)
        d_body = Gtk.Label(label=detail.description)
        d_body.add_css_class("detail-description")
        d_body.set_xalign(0)
        d_body.set_wrap(True)
        d_body.set_selectable(True)

        meta_pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for text in (
            f"ID: {detail.id}",
            f"Versão: {detail.version or 'Mais recente'}",
            f"Licença: {detail.license}",
            "Fonte: Flathub",
        ):
            pill = Gtk.Label(label=text)
            pill.add_css_class("virtus-tag")
            meta_pills.append(pill)

        desc_card.append(d_heading)
        desc_card.append(d_body)
        desc_card.append(meta_pills)
        self.detail_box.append(desc_card)

    def _render_deb_detail_body(self) -> None:
        pkg = self.active_deb_pkg
        if pkg is None:
            return

        header_card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        header_card.add_css_class("virtus-card")

        if self.active_detail is not None and self.active_detail.icon_url:
            header_card.append(self._make_icon_picture(self.active_detail.icon_url, size=84, fallback_title=pkg.name, app_id=pkg.flathub_id))
        else:
            header_card.append(self._make_deb_logo_slot(pkg, size=84))

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        info.set_hexpand(True)

        title = Gtk.Label(label=pkg.name)
        title.add_css_class("detail-title")
        title.set_xalign(0)

        badge_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        pub_lbl = Gtk.Label(label=pkg.publisher)
        pub_lbl.add_css_class("virtus-card-tagline")
        badge_row.append(pub_lbl)
        deb_pill = Gtk.Label(label="Pacote .deb")
        deb_pill.add_css_class("source-pill-deb")
        badge_row.append(deb_pill)
        sec_pill = Gtk.Label(label=pkg.section)
        sec_pill.add_css_class("virtus-tag")
        badge_row.append(sec_pill)
        if pkg.installed:
            ok_pill = Gtk.Label(label="Instalado")
            ok_pill.add_css_class("status-pill-ok")
            badge_row.append(ok_pill)

        summary = Gtk.Label(label=pkg.summary)
        summary.add_css_class("virtus-card-desc")
        summary.set_xalign(0)
        summary.set_wrap(True)

        info.append(title)
        info.append(badge_row)
        info.append(summary)
        header_card.append(info)

        act_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        act_box.set_valign(Gtk.Align.CENTER)
        busy_key = f"deb:{pkg.pkg_name}"

        if busy_key in self.busy_ids:
            busy_btn = Gtk.Button()
            busy_btn.add_css_class("virtus-btn-ghost")
            busy_btn.set_sensitive(False)
            sp = Gtk.Spinner()
            sp.start()
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            inner.append(sp)
            inner.append(Gtk.Label(label="Executando APT..."))
            busy_btn.set_child(inner)
            act_box.append(busy_btn)
        elif pkg.installed:
            if pkg.launch_bin:
                open_btn = Gtk.Button(label="▶ Abrir")
                open_btn.add_css_class("virtus-btn-launch")
                open_btn.connect("clicked", lambda *_, p=pkg: self._launch_deb(p))
                act_box.append(open_btn)
            rm_btn = Gtk.Button(label="Remover")
            rm_btn.add_css_class("virtus-btn-danger-ghost")
            rm_btn.connect("clicked", lambda *_, pn=pkg.pkg_name: self._remove_deb(pn))
            act_box.append(rm_btn)
        else:
            inst_btn = Gtk.Button(label="Instalar .deb")
            inst_btn.add_css_class("virtus-btn-primary")
            target = pkg.local_path or pkg.pkg_name
            inst_btn.connect("clicked", lambda *_, t=target, pn=pkg.pkg_name: self._install_deb(t, pn))
            act_box.append(inst_btn)

        header_card.append(act_box)
        self.detail_box.append(header_card)

        # Show real Luxmc showcase image in Luxmc's Detail Page
        if pkg.pkg_name == "luxmc":
            asset = resolve_asset_path("luxmc-showcase.jpg")
            if asset is not None and not self.smoke_test:
                s_lbl = Gtk.Label(label="Prévia do Launcher")
                s_lbl.add_css_class("section-heading")
                s_lbl.set_xalign(0)
                self.detail_box.append(s_lbl)
                frame = Gtk.Box()
                frame.add_css_class("screenshot-frame")
                frame.set_overflow(Gtk.Overflow.HIDDEN)
                frame.set_halign(Gtk.Align.START)
                pic = Gtk.Picture()
                pic.set_size_request(560, 315)
                pic.set_content_fit(Gtk.ContentFit.COVER)
                try:
                    pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(asset), 800, 450, True)
                    pic.set_paintable(Gdk.Texture.new_for_pixbuf(pix))
                except Exception:
                    pass
                frame.append(pic)
                self.detail_box.append(frame)

        desc_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        desc_card.add_css_class("virtus-card")
        d_heading = Gtk.Label(label="Detalhes do Pacote")
        d_heading.add_css_class("section-heading")
        d_heading.set_xalign(0)

        d_body = Gtk.Label(label=pkg.description or pkg.summary)
        d_body.add_css_class("detail-description")
        d_body.set_xalign(0)
        d_body.set_wrap(True)
        d_body.set_selectable(True)

        meta_pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        pills = [
            f"Pacote: {pkg.pkg_name}",
            f"Versão: {pkg.version}",
            f"Seção: {pkg.section}",
            "Fonte: Arquivo Local" if pkg.local_path else "Fonte: Repositório Nativo (APT)",
        ]
        for text in pills:
            pill = Gtk.Label(label=text)
            pill.add_css_class("virtus-tag")
            meta_pills.append(pill)

        desc_card.append(d_heading)
        desc_card.append(d_body)
        desc_card.append(meta_pills)
        self.detail_box.append(desc_card)

    # ------------------------------------------------------------------ Actions
    def _install_flatpak(self, app_id: str, name: str) -> None:
        if app_id in self.busy_ids:
            return
        self.busy_ids.add(app_id)
        self._show_toast(f"Instalando {name} via Flathub...")
        self._render_detail()

        def on_done(ok: bool, msg: str) -> None:
            self.busy_ids.discard(app_id)
            if ok:
                self._refresh_all()
            self._show_toast(msg)
            self._render_detail()

        self.backend.install_app_async(app_id, on_done)

    def _uninstall_flatpak(self, app_id: str, name: str) -> None:
        if app_id in self.busy_ids:
            return
        self.busy_ids.add(app_id)
        self._show_toast(f"Removendo {name}...")
        self._render_detail()

        def on_done(ok: bool, msg: str) -> None:
            self.busy_ids.discard(app_id)
            if ok:
                self.installed_apps.pop(app_id, None)
                self._refresh_all()
            self._show_toast(msg)
            if self.main_stack.get_visible_child_name() == "detail":
                self._render_detail()

        self.backend.uninstall_app_async(app_id, on_done)

    def _install_deb(self, target: str, pkg_name: str) -> None:
        busy_key = f"deb:{pkg_name}"
        if busy_key in self.busy_ids:
            return
        self.busy_ids.add(busy_key)
        self._show_toast(f"Instalando pacote '{pkg_name}'...")
        if self.main_stack.get_visible_child_name() == "detail":
            self._render_detail()

        def on_done(ok: bool, msg: str) -> None:
            self.busy_ids.discard(busy_key)
            if ok and self.active_deb_pkg and self.active_deb_pkg.pkg_name == pkg_name:
                self.active_deb_pkg = DebPackageInfo(
                    pkg_name=self.active_deb_pkg.pkg_name,
                    name=self.active_deb_pkg.name,
                    summary=self.active_deb_pkg.summary,
                    version=self.active_deb_pkg.version,
                    section=self.active_deb_pkg.section,
                    installed=True,
                    publisher=self.active_deb_pkg.publisher,
                    icon_name=self.active_deb_pkg.icon_name,
                    flathub_id=self.active_deb_pkg.flathub_id,
                    accent_color=self.active_deb_pkg.accent_color,
                    launch_bin=self.active_deb_pkg.launch_bin,
                    local_path=self.active_deb_pkg.local_path,
                    description=self.active_deb_pkg.description,
                )
            self._refresh_debs()
            self._show_toast(msg)
            if self.main_stack.get_visible_child_name() == "detail":
                self._render_detail()

        self.deb_backend.install_async(target, on_done)

    def _remove_deb(self, pkg_name: str) -> None:
        busy_key = f"deb:{pkg_name}"
        if busy_key in self.busy_ids:
            return
        self.busy_ids.add(busy_key)
        self._show_toast(f"Removendo pacote '{pkg_name}'...")
        if self.main_stack.get_visible_child_name() == "detail":
            self._render_detail()

        def on_done(ok: bool, msg: str) -> None:
            self.busy_ids.discard(busy_key)
            if ok and self.active_deb_pkg and self.active_deb_pkg.pkg_name == pkg_name:
                self.active_deb_pkg = DebPackageInfo(
                    pkg_name=self.active_deb_pkg.pkg_name,
                    name=self.active_deb_pkg.name,
                    summary=self.active_deb_pkg.summary,
                    version=self.active_deb_pkg.version,
                    section=self.active_deb_pkg.section,
                    installed=False,
                    publisher=self.active_deb_pkg.publisher,
                    icon_name=self.active_deb_pkg.icon_name,
                    flathub_id=self.active_deb_pkg.flathub_id,
                    accent_color=self.active_deb_pkg.accent_color,
                    launch_bin=self.active_deb_pkg.launch_bin,
                    local_path=self.active_deb_pkg.local_path,
                    description=self.active_deb_pkg.description,
                )
            self._refresh_debs()
            self._show_toast(msg)
            if self.main_stack.get_visible_child_name() == "detail":
                self._render_detail()

        self.deb_backend.remove_async(pkg_name, on_done)

    def _run_flatpak_updates(self) -> None:
        if self._updating_all or self._updating_apt or self._updating_flatpak:
            return
        self._updating_flatpak = True
        self.section_dirty.add("updates")
        self._ensure_section_rendered("updates")

        def on_done(ok: bool, msg: str) -> None:
            self._updating_flatpak = False
            self._show_toast(msg)
            if ok:
                self._refresh_updates()
            self.section_dirty.add("updates")
            self._ensure_section_rendered("updates")

        self.backend.update_all_async(on_done)

    def _run_apt_upgrade(self) -> None:
        if self._updating_all or self._updating_apt or self._updating_flatpak:
            return
        self._updating_apt = True
        self.section_dirty.add("updates")
        self._ensure_section_rendered("updates")

        def on_done(ok: bool, msg: str) -> None:
            self._updating_apt = False
            self._show_toast(msg)
            if ok:
                self._refresh_updates()
                self._refresh_debs()
            self.section_dirty.add("updates")
            self._ensure_section_rendered("updates")

        self.deb_backend.upgrade_system_async(on_done)

    def _run_update_all(self) -> None:
        if self._updating_all or self._updating_apt or self._updating_flatpak:
            return
        has_fp = bool(self.pending_updates)
        has_apt = bool(self.pending_apt_updates)
        if not has_fp and not has_apt:
            return

        self._updating_all = True
        self._updating_flatpak = has_fp
        self._updating_apt = has_apt
        self.section_dirty.add("updates")
        self._ensure_section_rendered("updates")

        def finish(msg: str) -> None:
            self._updating_all = False
            self._updating_flatpak = False
            self._updating_apt = False
            self._show_toast(msg)
            self._refresh_updates()
            self._refresh_debs()
            self.section_dirty.add("updates")
            self._ensure_section_rendered("updates")

        def step_apt() -> None:
            if not has_apt:
                finish("Todos os aplicativos Flathub foram atualizados!")
                return
            self._updating_apt = True
            self.deb_backend.upgrade_system_async(lambda _ok, m: finish(m))

        if has_fp:
            self.backend.update_all_async(
                lambda ok, m: (
                    setattr(self, "_updating_flatpak", False),
                    step_apt() if ok else finish(m),
                )
            )
        else:
            step_apt()

    def _check_ota_now(self) -> None:
        self._show_toast("Verificando predabr/Virtus-Os no GitHub...")
        check_ota_async(
            lambda res: (
                setattr(self, "ota_status", res),
                self._show_toast(res.title),
                self.section_dirty.add("updates"),
                self._ensure_section_rendered("updates"),
            )
        )

    def _run_ota_update(self) -> None:
        if self._updating_ota or not self.ota_status or not self.ota_status.download_url:
            return
        self._updating_ota = True
        self.section_dirty.add("updates")
        self._ensure_section_rendered("updates")
        self._show_toast("Baixando e aplicando atualização oficial do Virtus OS...")

        def on_done(ok: bool, msg: str) -> None:
            self._updating_ota = False
            self._show_toast(msg)
            if ok:
                self._check_ota_now()
            self.section_dirty.add("updates")
            self._ensure_section_rendered("updates")

        apply_ota_async(self.ota_status.download_url, self.ota_status.remote_version, on_done)

    def _launch(self, app_id: str) -> None:
        ok, msg = self.backend.launch_app(app_id)
        self._show_toast(msg if ok else f"Erro: {msg}")

    def _launch_deb(self, pkg: DebPackageInfo) -> None:
        ok, msg = self.deb_backend.launch_deb(pkg)
        self._show_toast(msg if ok else f"Erro: {msg}")


class VirtusStoreApp(Adw.Application):
    """GTK4/Adw Application wrapper for Virtus Store."""

    def __init__(self, smoke_test: bool = False, initial_deb: Path | None = None) -> None:
        super().__init__(application_id="com.virtusos.Store")
        self.smoke_test = smoke_test
        self.initial_deb = initial_deb
        self.connect("activate", self._on_activate)

    def _on_activate(self, _app: Adw.Application) -> None:
        configure_dark_adwaita()
        load_virtus_css()
        win = VirtusStoreWindow(self, smoke_test=self.smoke_test, initial_deb=self.initial_deb)
        if self.smoke_test:
            GLib.idle_add(lambda: (win.close(), self.quit(), False)[-1])
        win.present()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Virtus Store")
    parser.add_argument("deb_file", nargs="?", help="Optional local .deb package to inspect")
    parser.add_argument("--smoke-test", action="store_true", help="Run non-interactive startup check")
    args, remaining = parser.parse_known_args(argv)

    if args.smoke_test:
        assert len(FALLBACK_APPS) >= 10
        load_virtus_css()

    initial_deb = Path(args.deb_file) if args.deb_file and Path(args.deb_file).exists() else None
    app = VirtusStoreApp(smoke_test=args.smoke_test, initial_deb=initial_deb)
    return app.run([sys.argv[0], *remaining])


if __name__ == "__main__":
    raise SystemExit(main())
