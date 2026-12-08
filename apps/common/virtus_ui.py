"""Shared GTK4 / Libadwaita UI components & GPU-rendered Bezier charts for Virtus OS."""

from __future__ import annotations

from collections import deque
import math
from pathlib import Path
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gsk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Adw, Gdk, GdkPixbuf, Graphene, Gsk, Gtk  # noqa: E402

THEME_CSS_PATH = Path(__file__).resolve().parent / "virtus_theme.css"
REPO_ICONS_DIR = Path(__file__).resolve().parents[2] / "theme" / "icons"
REPO_APP_ICONS_DIR = REPO_ICONS_DIR / "apps"
REPO_ASSETS_DIR = Path(__file__).resolve().parents[2] / "theme" / "assets"
SYSTEM_ASSETS_DIR = Path("/opt/virtus/assets")
SYSTEM_ICONS_SEARCH = (
    Path("/usr/share/icons/hicolor/512x512/apps"),
    Path("/usr/share/icons/hicolor/256x256/apps"),
    Path("/usr/share/icons/hicolor/128x128/apps"),
    Path("/usr/share/icons/hicolor/scalable/apps"),
    Path("/usr/share/pixmaps"),
)

_css_loaded = False
_accent_provider: Gtk.CssProvider | None = None
_brand_texture_cache: dict[tuple[str, int], Gdk.Texture] = {}


def resolve_asset_path(filename: str) -> Path | None:
    """Resolve an image/media asset from repo or installed /opt/virtus/assets."""
    for base in (REPO_ASSETS_DIR, SYSTEM_ASSETS_DIR):
        candidate = base / filename
        if candidate.exists():
            return candidate
    return None


def resolve_brand_icon_path(name: str) -> Path | None:
    """Resolve an official Virtus OS or installed app icon from repo or system paths."""
    if not name:
        return None
    for ext in ("png", "svg"):
        candidate = REPO_ICONS_DIR / f"{name}.{ext}"
        if candidate.exists():
            return candidate
    for ext in ("png", "svg"):
        candidate = REPO_APP_ICONS_DIR / f"{name}.{ext}"
        if candidate.exists():
            return candidate
    for ext in ("png", "svg"):
        for base in SYSTEM_ICONS_SEARCH:
            candidate = base / f"{name}.{ext}"
            if candidate.exists():
                return candidate
    return None


def load_brand_logo(name: str, size: int = 28) -> Gtk.Widget:
    """Render an official SVG/PNG app or brand logo as a crisp Gtk.Picture."""
    key = (name, size)
    texture = _brand_texture_cache.get(key)
    if texture is None:
        path = resolve_brand_icon_path(name)
        if path is not None:
            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), size, size, True)
                texture = Gdk.Texture.new_for_pixbuf(pixbuf)
                _brand_texture_cache[key] = texture
            except Exception:
                texture = None

    if texture is not None:
        pic = Gtk.Picture.new_for_paintable(texture)
        pic.set_size_request(size, size)
        pic.set_can_shrink(False)
        pic.set_content_fit(Gtk.ContentFit.CONTAIN)
        return pic

    img = Gtk.Image.new_from_icon_name("application-x-executable-symbolic")
    img.set_pixel_size(min(size, 42))
    return img


class _SquircleGradient(Gtk.Widget):
    """GPU-rendered rounded squircle background for monogram app tiles."""

    def __init__(self, color_hex: str, size: int) -> None:
        super().__init__()
        self.color_hex = color_hex
        self.set_size_request(size, size)

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        w = float(self.get_width())
        h = float(self.get_height())
        if w <= 2.0 or h <= 2.0:
            return
        rect = Graphene.Rect()
        rect.init(0.0, 0.0, w, h)
        rrect = Gsk.RoundedRect()
        rrect.init_from_rect(rect, max(8.0, w * 0.24))
        snapshot.push_rounded_clip(rrect)

        top = Gsk.ColorStop()
        top.offset = 0.0
        top.color = _hex_to_rgba(self.color_hex, 0.95)
        bot = Gsk.ColorStop()
        bot.offset = 1.0
        bot.color = _hex_to_rgba(self.color_hex, 0.62)

        p1 = Graphene.Point(); p1.init(0.0, 0.0)
        p2 = Graphene.Point(); p2.init(w, h)
        snapshot.append_linear_gradient(rect, p1, p2, [top, bot])
        snapshot.pop()


def create_app_monogram(title: str, color_hex: str = "#6E4BFF", size: int = 52) -> Gtk.Widget:
    """Create a colorful squircle monogram icon tile for CLI/APT packages without artwork."""
    clean = "".join(ch for ch in title.strip() if ch.isalnum() or ch == " ")
    words = clean.split()
    if len(words) >= 2:
        letters = (words[0][0] + words[1][0]).upper()
    elif words:
        letters = words[0][:2].upper()
    else:
        letters = "AP"

    overlay = Gtk.Overlay()
    overlay.set_size_request(size, size)
    overlay.set_child(_SquircleGradient(color_hex, size))

    lbl = Gtk.Label(label=letters)
    lbl.add_css_class("monogram-text")
    lbl.set_halign(Gtk.Align.CENTER)
    lbl.set_valign(Gtk.Align.CENTER)
    overlay.add_overlay(lbl)
    return overlay


def load_virtus_css() -> bool:
    """Load the shared Virtus OS stylesheet onto the active GDK display."""
    global _css_loaded
    display = Gdk.Display.get_default()
    if display is None:
        return False

    if not _css_loaded:
        css_text = THEME_CSS_PATH.read_text(encoding="utf-8")
        provider = Gtk.CssProvider()
        provider.load_from_string(css_text)
        Gtk.StyleContext.add_provider_for_display(
            display,
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_USER,
        )
        _css_loaded = True
    return True


def apply_accent_override(accent_hex: str) -> None:
    """Apply a live accent color override across Virtus widgets."""
    global _accent_provider
    display = Gdk.Display.get_default()
    if display is None:
        return

    if _accent_provider is None:
        _accent_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            display,
            _accent_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_USER + 1,
        )

    css = f"""
    button.virtus-btn-primary {{
        background-color: {accent_hex};
    }}
    button.segmented-btn-active {{
        border-color: {accent_hex};
    }}
    entry.virtus-search:focus-within,
    button.app-card:hover {{
        border-color: {accent_hex};
    }}
    scale highlight {{
        background-color: {accent_hex};
    }}
    """
    _accent_provider.load_from_string(css)


def configure_dark_adwaita() -> None:
    """Force dark color scheme across Adwaita widgets."""
    style_manager = Adw.StyleManager.get_default()
    style_manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK)


def create_traffic_lights(window: Gtk.Window) -> Gtk.Box:
    """Create red/yellow/green macOS-inspired window control buttons."""
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    box.add_css_class("virtus-traffic-box")
    box.set_valign(Gtk.Align.CENTER)

    controls = [
        ("traffic-close", "×", "Fechar", lambda *_: window.close()),
        ("traffic-minimize", "−", "Minimizar", lambda *_: window.minimize()),
        (
            "traffic-maximize",
            "+",
            "Maximizar / Restaurar",
            lambda *_: window.unmaximize() if window.is_maximized() else window.maximize(),
        ),
    ]

    for css_class, glyph, tooltip, callback in controls:
        btn = Gtk.Button()
        btn.add_css_class("traffic-btn")
        btn.add_css_class(css_class)
        btn.set_tooltip_text(tooltip)
        btn.set_can_focus(False)

        lbl = Gtk.Label(label=glyph)
        lbl.add_css_class("traffic-glyph")
        lbl.set_halign(Gtk.Align.CENTER)
        lbl.set_valign(Gtk.Align.CENTER)
        btn.set_child(lbl)
        btn.connect("clicked", callback)
        box.append(btn)

    return box


def create_virtus_headerbar(
    window: Gtk.Window,
    title_widget: Gtk.Widget | None = None,
    end_widget: Gtk.Widget | None = None,
) -> Adw.HeaderBar:
    """Build a minimalist Adw.HeaderBar with left traffic-light controls."""
    header = Adw.HeaderBar()
    header.add_css_class("virtus-headerbar")
    header.set_show_start_title_buttons(False)
    header.set_show_end_title_buttons(False)
    header.pack_start(create_traffic_lights(window))

    if title_widget is not None:
        header.set_title_widget(title_widget)
    if end_widget is not None:
        header.pack_end(end_widget)

    return header


def _hex_to_rgba(hex_color: str, alpha: float = 1.0) -> Gdk.RGBA:
    rgba = Gdk.RGBA()
    if not rgba.parse(hex_color):
        rgba.parse("#3B82F6")
    rgba.alpha = alpha
    return rgba


class SparklineChart(Gtk.Widget):
    """Smooth Bezier GPU-accelerated live sparkline area graph (0..100) with glowing endpoint."""

    def __init__(self, color_hex: str = "#6E4BFF", max_points: int = 36, height: int = 84) -> None:
        super().__init__()
        self.color_hex = color_hex
        self.max_points = max_points
        self.values: deque[float] = deque(maxlen=max_points)
        self._seeded = False
        self.set_size_request(-1, height)
        self.set_hexpand(True)

    def set_color(self, color_hex: str) -> None:
        self.color_hex = color_hex
        self.queue_draw()

    def set_values(self, points: list[float], color_hex: str | None = None) -> None:
        if color_hex is not None:
            self.color_hex = color_hex
        self.values.clear()
        for p in points[-self.max_points :]:
            self.values.append(max(0.0, min(100.0, float(p))))
        self._seeded = len(self.values) > 0
        self.queue_draw()

    def push_value(self, value: float) -> None:
        clamped = max(0.0, min(100.0, float(value)))
        if not self._seeded:
            if clamped > 0.0 or len(self.values) >= 2:
                self.values.clear()
                for _ in range(self.max_points - 1):
                    self.values.append(clamped)
                self._seeded = True
        self.values.append(clamped)
        self.queue_draw()

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        width = float(self.get_width())
        height = float(self.get_height())
        if width <= 8.0 or height <= 8.0:
            return

        well_rect = Graphene.Rect()
        well_rect.init(0.0, 0.0, width, height)
        rounded = Gsk.RoundedRect()
        rounded.init_from_rect(well_rect, 10.0)
        snapshot.push_rounded_clip(rounded)
        snapshot.append_color(_hex_to_rgba("#131228", 1.0), well_rect)

        grid_color = _hex_to_rgba("#FFFFFF", 0.05)
        grid_rect = Graphene.Rect()
        for frac in (0.25, 0.5, 0.75):
            grid_rect.init(0.0, height * frac, width, 1.0)
            snapshot.append_color(grid_color, grid_rect)

        pts = list(self.values)
        if len(pts) < 2:
            pts = [0.0, 0.0]

        n = len(pts)
        pad_x = 6.0
        pad_top = 10.0
        pad_bottom = 8.0
        usable_w = max(4.0, width - pad_x * 2.0)
        usable_h = max(4.0, height - pad_top - pad_bottom)
        step_x = usable_w / float(n - 1)

        coords: list[tuple[float, float]] = [
            (pad_x + idx * step_x, pad_top + usable_h * (1.0 - (val / 100.0)))
            for idx, val in enumerate(pts)
        ]

        fill_builder = Gsk.PathBuilder.new()
        line_builder = Gsk.PathBuilder.new()

        fill_builder.move_to(coords[0][0], height)
        fill_builder.line_to(coords[0][0], coords[0][1])
        line_builder.move_to(coords[0][0], coords[0][1])

        for i in range(len(coords) - 1):
            x0, y0 = coords[i]
            x1, y1 = coords[i + 1]
            cx = (x0 + x1) * 0.5
            fill_builder.cubic_to(cx, y0, cx, y1, x1, y1)
            line_builder.cubic_to(cx, y0, cx, y1, x1, y1)

        fill_builder.line_to(coords[-1][0], height)
        fill_builder.close()
        fill_path = fill_builder.to_path()
        line_path = line_builder.to_path()

        snapshot.push_fill(fill_path, Gsk.FillRule.WINDING)
        stop_top = Gsk.ColorStop()
        stop_top.offset = 0.0
        stop_top.color = _hex_to_rgba(self.color_hex, 0.36)
        stop_mid = Gsk.ColorStop()
        stop_mid.offset = 0.65
        stop_mid.color = _hex_to_rgba(self.color_hex, 0.12)
        stop_bot = Gsk.ColorStop()
        stop_bot.offset = 1.0
        stop_bot.color = _hex_to_rgba(self.color_hex, 0.01)

        p_start = Graphene.Point(); p_start.init(0.0, 0.0)
        p_end = Graphene.Point(); p_end.init(0.0, height)
        snapshot.append_linear_gradient(well_rect, p_start, p_end, [stop_top, stop_mid, stop_bot])
        snapshot.pop()

        stroke = Gsk.Stroke.new(2.3)
        stroke.set_line_join(Gsk.LineJoin.ROUND)
        stroke.set_line_cap(Gsk.LineCap.ROUND)
        snapshot.append_stroke(line_path, stroke, _hex_to_rgba(self.color_hex, 0.96))

        lx, ly = coords[-1]
        halo_builder = Gsk.PathBuilder.new()
        halo_center = Graphene.Point(); halo_center.init(lx, ly)
        halo_builder.add_circle(halo_center, 6.5)
        snapshot.push_fill(halo_builder.to_path(), Gsk.FillRule.WINDING)
        snapshot.append_color(_hex_to_rgba(self.color_hex, 0.30), well_rect)
        snapshot.pop()

        dot_builder = Gsk.PathBuilder.new()
        dot_builder.add_circle(halo_center, 3.2)
        snapshot.push_fill(dot_builder.to_path(), Gsk.FillRule.WINDING)
        snapshot.append_color(_hex_to_rgba("#FFFFFF", 0.98), well_rect)
        snapshot.pop()

        snapshot.pop()


class RadialGauge(Gtk.Widget):
    """NZXT CAM / Armoury Crate style 270-degree GPU-rendered glowing arc gauge."""

    def __init__(self, color_hex: str = "#6E4BFF", size: int = 128) -> None:
        super().__init__()
        self.color_hex = color_hex
        self.fraction = 0.0
        self.set_size_request(size, size)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)

    def set_value(self, fraction: float, color_hex: str | None = None) -> None:
        self.fraction = max(0.0, min(1.0, float(fraction)))
        if color_hex is not None:
            self.color_hex = color_hex
        self.queue_draw()

    def _build_arc_path(
        self,
        cx: float,
        cy: float,
        radius: float,
        start_deg: float,
        sweep_deg: float,
        steps: int = 48,
    ) -> Gsk.Path:
        builder = Gsk.PathBuilder.new()
        seg = max(4, steps)
        for i in range(seg + 1):
            ang = math.radians(start_deg + sweep_deg * (i / float(seg)))
            px = cx + radius * math.cos(ang)
            py = cy + radius * math.sin(ang)
            if i == 0:
                builder.move_to(px, py)
            else:
                builder.line_to(px, py)
        return builder.to_path()

    def do_snapshot(self, snapshot: Gtk.Snapshot) -> None:
        w = float(self.get_width())
        h = float(self.get_height())
        if w <= 16.0 or h <= 16.0:
            return

        cx = w * 0.5
        cy = h * 0.5
        radius = min(cx, cy) - 11.0
        start_deg = 135.0
        total_sweep = 270.0

        # Background track
        bg_path = self._build_arc_path(cx, cy, radius, start_deg, total_sweep, 48)
        bg_stroke = Gsk.Stroke.new(9.5)
        bg_stroke.set_line_cap(Gsk.LineCap.ROUND)
        bg_stroke.set_line_join(Gsk.LineJoin.ROUND)
        snapshot.append_stroke(bg_path, bg_stroke, _hex_to_rgba("#FFFFFF", 0.075))

        if self.fraction <= 0.005:
            return

        active_sweep = total_sweep * self.fraction
        fg_path = self._build_arc_path(cx, cy, radius, start_deg, active_sweep, max(8, int(48 * self.fraction)))

        # Soft outer glow stroke
        glow_stroke = Gsk.Stroke.new(16.0)
        glow_stroke.set_line_cap(Gsk.LineCap.ROUND)
        glow_stroke.set_line_join(Gsk.LineJoin.ROUND)
        snapshot.append_stroke(fg_path, glow_stroke, _hex_to_rgba(self.color_hex, 0.22))

        # Crisp bright foreground arc
        fg_stroke = Gsk.Stroke.new(9.5)
        fg_stroke.set_line_cap(Gsk.LineCap.ROUND)
        fg_stroke.set_line_join(Gsk.LineJoin.ROUND)
        snapshot.append_stroke(fg_path, fg_stroke, _hex_to_rgba(self.color_hex, 0.96))

        # Bright tip highlight dot
        end_rad = math.radians(start_deg + active_sweep)
        tx = cx + radius * math.cos(end_rad)
        ty = cy + radius * math.sin(end_rad)
        bounds = Graphene.Rect(); bounds.init(0.0, 0.0, w, h)
        dot_builder = Gsk.PathBuilder.new()
        pt = Graphene.Point(); pt.init(tx, ty)
        dot_builder.add_circle(pt, 3.0)
        snapshot.push_fill(dot_builder.to_path(), Gsk.FillRule.WINDING)
        snapshot.append_color(_hex_to_rgba("#FFFFFF", 0.96), bounds)
        snapshot.pop()


def create_radial_gauge_card(
    kicker: str,
    color_hex: str = "#6E4BFF",
) -> tuple[Gtk.Box, RadialGauge, Gtk.Label, Gtk.Label, Gtk.Label]:
    """Build an NZXT CAM style card with a centered RadialGauge and crisp footer readout."""
    card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    card.add_css_class("virtus-card")
    card.set_halign(Gtk.Align.FILL)

    overlay = Gtk.Overlay()
    gauge = RadialGauge(color_hex=color_hex, size=128)
    overlay.set_child(gauge)

    center_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
    center_box.set_halign(Gtk.Align.CENTER)
    center_box.set_valign(Gtk.Align.CENTER)

    val_lbl = Gtk.Label(label="--")
    val_lbl.add_css_class("gauge-center-val")
    lbl_kicker = Gtk.Label(label=kicker)
    lbl_kicker.add_css_class("gauge-center-lbl")
    center_box.append(val_lbl)
    center_box.append(lbl_kicker)
    overlay.add_overlay(center_box)

    footer_lbl = Gtk.Label(label="...")
    footer_lbl.add_css_class("metric-sub")
    footer_lbl.set_halign(Gtk.Align.CENTER)
    footer_lbl.set_ellipsize(3)

    card.append(overlay)
    card.append(footer_lbl)
    return card, gauge, val_lbl, lbl_kicker, footer_lbl
