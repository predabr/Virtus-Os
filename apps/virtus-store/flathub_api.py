"""Flathub API v2 client and asynchronous icon/screenshot image loader."""

from __future__ import annotations

import hashlib
import html
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

API_BASE = "https://flathub.org/api/v2"
USER_AGENT = "VirtusStore/0.2 (+https://virtusos.local)"
CACHE_ROOT = Path.home() / ".cache" / "virtus-store"
API_CACHE_DIR = CACHE_ROOT / "api"
MEDIA_CACHE_DIR = CACHE_ROOT / "media"
API_CACHE_TTL_SEC = 3600


@dataclass(frozen=True)
class AppSummary:
    id: str
    name: str
    summary: str
    developer: str
    icon_url: str
    verified: bool
    categories: tuple[str, ...] = ()
    installs_last_month: int = 0


@dataclass(frozen=True)
class AppDetail:
    id: str
    name: str
    summary: str
    description: str
    developer: str
    icon_url: str
    verified: bool
    license: str
    version: str
    screenshots: tuple[str, ...]
    categories: tuple[str, ...]
    homepage: str


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = re.sub(r"</?(p|li|br|h[1-6]|ul|ol)[^>]*>", "\n", raw, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    lines = [line.strip() for line in text.splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    return cleaned.strip()


def _parse_hit(hit: dict) -> AppSummary:
    app_id = str(hit.get("app_id") or hit.get("id") or "").strip()
    name = str(hit.get("name") or app_id).strip()
    summary = str(hit.get("summary") or "Aplicativo disponível via Flathub").strip()
    developer = str(hit.get("developer_name") or "Comunidade Flathub").strip()
    icon_url = str(hit.get("icon") or "").strip()
    verified = bool(hit.get("verification_verified", False))
    cats = tuple(str(c) for c in (hit.get("categories") or ()) if c)
    installs = int(hit.get("installs_last_month") or 0)
    return AppSummary(
        id=app_id,
        name=name,
        summary=summary,
        developer=developer,
        icon_url=icon_url,
        verified=verified,
        categories=cats,
        installs_last_month=installs,
    )


def _extract_screenshot_urls(raw_shots: list) -> tuple[str, ...]:
    urls: list[str] = []
    for shot in raw_shots or []:
        if not isinstance(shot, dict):
            continue
        sizes = shot.get("sizes") or []
        chosen = ""
        for s in sizes:
            src = str(s.get("src") or "")
            width = str(s.get("width") or "")
            if width in ("752", "1000", "1248") and src:
                chosen = src
                break
        if not chosen and sizes:
            chosen = str(sizes[0].get("src") or "")
        if not chosen:
            chosen = str(shot.get("default") or "")
        if chosen:
            urls.append(chosen)
        if len(urls) >= 5:
            break
    return tuple(urls)


class FlathubClient:
    """Async HTTP + disk-cached client for Flathub API v2."""

    def __init__(self, executor: ThreadPoolExecutor | None = None) -> None:
        self._executor = executor or ThreadPoolExecutor(max_workers=4, thread_name_prefix="flathub-api")

    def _cache_path(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return API_CACHE_DIR / f"{digest}.json"

    def _read_cache(self, key: str) -> dict | list | None:
        path = self._cache_path(key)
        if not path.exists():
            return None
        try:
            if time.time() - path.stat().st_mtime > API_CACHE_TTL_SEC:
                return None
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def _write_cache(self, key: str, payload: dict | list) -> None:
        try:
            API_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            self._cache_path(key).write_text(json.dumps(payload), encoding="utf-8")
        except Exception:
            pass

    def _get_json(self, url: str) -> dict:
        cached = self._read_cache(url)
        if isinstance(cached, dict):
            return cached
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if isinstance(data, dict):
            self._write_cache(url, data)
            return data
        return {}

    def _post_json(self, url: str, body: dict) -> dict:
        cache_key = f"{url}:{json.dumps(body, sort_keys=True)}"
        cached = self._read_cache(cache_key)
        if isinstance(cached, dict):
            return cached
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if isinstance(data, dict):
            self._write_cache(cache_key, data)
            return data
        return {}

    def fetch_collection_sync(self, collection: str, page: int = 1, per_page: int = 24) -> tuple[list[AppSummary], int]:
        url = f"{API_BASE}/collection/{urllib.parse.quote(collection)}?page={page}&per_page={per_page}"
        data = self._get_json(url)
        hits = [_parse_hit(h) for h in data.get("hits", []) if isinstance(h, dict)]
        total = int(data.get("totalHits") or len(hits))
        return [h for h in hits if h.id], total

    def fetch_category_sync(self, category: str, page: int = 1, per_page: int = 24) -> tuple[list[AppSummary], int]:
        url = f"{API_BASE}/collection/category/{urllib.parse.quote(category)}?page={page}&per_page={per_page}"
        data = self._get_json(url)
        hits = [_parse_hit(h) for h in data.get("hits", []) if isinstance(h, dict)]
        total = int(data.get("totalHits") or len(hits))
        return [h for h in hits if h.id], total

    def search_sync(self, query: str) -> list[AppSummary]:
        url = f"{API_BASE}/search"
        data = self._post_json(url, {"query": query, "filters": []})
        hits = [_parse_hit(h) for h in data.get("hits", []) if isinstance(h, dict)]
        return [h for h in hits if h.id]

    def fetch_detail_sync(self, app_id: str, fallback: AppSummary | None = None) -> AppDetail:
        url = f"{API_BASE}/appstream/{urllib.parse.quote(app_id)}"
        data = self._get_json(url)

        name = str(data.get("name") or (fallback.name if fallback else app_id)).strip()
        summary = str(data.get("summary") or (fallback.summary if fallback else "")).strip()
        description = _strip_html(str(data.get("description") or "")) or summary
        developer = str(data.get("developer_name") or (fallback.developer if fallback else "Flathub")).strip()
        icon_url = str(data.get("icon") or (fallback.icon_url if fallback else "")).strip()
        verified = bool(
            data.get("verification_verified")
            or (data.get("metadata") or {}).get("flathub::verification::verified")
            or (fallback.verified if fallback else False)
        )
        license_str = str(data.get("project_license") or "Open Source").strip()
        releases = data.get("releases") or []
        version = str(releases[0].get("version") or "") if releases and isinstance(releases[0], dict) else ""
        screenshots = _extract_screenshot_urls(data.get("screenshots") or [])
        cats = tuple(str(c) for c in (data.get("categories") or (fallback.categories if fallback else ())) if c)
        urls_map = data.get("urls") or {}
        homepage = str(urls_map.get("homepage") or f"https://flathub.org/apps/{app_id}")

        return AppDetail(
            id=app_id,
            name=name,
            summary=summary,
            description=description,
            developer=developer,
            icon_url=icon_url,
            verified=verified,
            license=license_str,
            version=version,
            screenshots=screenshots,
            categories=cats,
            homepage=homepage,
        )

    def fetch_collection_async(
        self,
        collection: str,
        page: int,
        per_page: int,
        callback: Callable[[list[AppSummary], int, str | None], None],
    ) -> None:
        def task() -> None:
            try:
                items, total = self.fetch_collection_sync(collection, page, per_page)
                GLib.idle_add(callback, items, total, None)
            except Exception as exc:
                GLib.idle_add(callback, [], 0, str(exc))

        self._executor.submit(task)

    def fetch_category_async(
        self,
        category: str,
        page: int,
        per_page: int,
        callback: Callable[[list[AppSummary], int, str | None], None],
    ) -> None:
        def task() -> None:
            try:
                items, total = self.fetch_category_sync(category, page, per_page)
                GLib.idle_add(callback, items, total, None)
            except Exception as exc:
                GLib.idle_add(callback, [], 0, str(exc))

        self._executor.submit(task)

    def search_async(
        self,
        query: str,
        callback: Callable[[list[AppSummary], str | None], None],
    ) -> None:
        def task() -> None:
            try:
                items = self.search_sync(query)
                GLib.idle_add(callback, items, None)
            except Exception as exc:
                GLib.idle_add(callback, [], str(exc))

        self._executor.submit(task)

    def fetch_detail_async(
        self,
        app_id: str,
        fallback: AppSummary | None,
        callback: Callable[[AppDetail | None, str | None], None],
    ) -> None:
        def task() -> None:
            try:
                detail = self.fetch_detail_sync(app_id, fallback=fallback)
                GLib.idle_add(callback, detail, None)
            except Exception as exc:
                GLib.idle_add(callback, None, str(exc))

        self._executor.submit(task)


class ImageLoader:
    """Thread-pooled image downloader with disk & Gdk.Texture memory cache."""

    def __init__(self, max_workers: int = 6) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="virtus-img")
        self._textures: dict[tuple[str, int, int], Gdk.Texture] = {}
        self._lock = threading.Lock()
        self._inflight: dict[tuple[str, int, int], list[Gtk.Box]] = {}

    def _media_path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        suffix = Path(urllib.parse.urlparse(url).path).suffix or ".png"
        if len(suffix) > 6:
            suffix = ".png"
        return MEDIA_CACHE_DIR / f"{digest}{suffix}"

    def _download_file(self, url: str) -> Path | None:
        path = self._media_path(url)
        if path.exists() and path.stat().st_size > 0:
            return path
        try:
            MEDIA_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = resp.read()
            if not data:
                return None
            tmp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
            return path
        except Exception:
            try:
                tmp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                pass
            return None

    def load_into_picture(
        self,
        url: str,
        widget: Gtk.Picture,
        width: int = 52,
        height: int = 52,
    ) -> None:
        if not url:
            return
        cache_key = (url, width, height)
        if cache_key in self._textures:
            widget.set_paintable(self._textures[cache_key])
            return

        def task() -> None:
            path = self._download_file(url)
            if path is None:
                return
            try:
                if width > 0 and height > 0:
                    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), width, height, True)
                else:
                    pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(path))
                texture = Gdk.Texture.new_for_pixbuf(pixbuf)
            except Exception:
                return

            def apply_ui() -> bool:
                self._textures[cache_key] = texture
                try:
                    if widget.get_parent() is not None:
                        widget.set_paintable(texture)
                except Exception:
                    pass
                return False

            GLib.idle_add(apply_ui)

        self._executor.submit(task)

    def load_into_slot(self, url: str, slot: Gtk.Box, size: int = 52) -> None:
        """Keep fallback monogram visible until image texture is downloaded and decoded."""
        if not url:
            return

        def swap(target_slot: Gtk.Box, texture: Gdk.Texture) -> None:
            if target_slot.get_parent() is None:
                return
            while True:
                ch = target_slot.get_first_child()
                if ch is None:
                    break
                target_slot.remove(ch)
            pic = Gtk.Picture.new_for_paintable(texture)
            pic.set_size_request(size, size)
            pic.set_can_shrink(True)
            pic.set_content_fit(Gtk.ContentFit.CONTAIN)
            target_slot.append(pic)

        cache_key = (url, size, size)
        cached = self._textures.get(cache_key)
        if cached is not None:
            swap(slot, cached)
            return

        with self._lock:
            waiting = self._inflight.get(cache_key)
            if waiting is not None:
                waiting.append(slot)
                return
            self._inflight[cache_key] = [slot]

        def task() -> None:
            texture: Gdk.Texture | None = None
            path = self._download_file(url)
            if path is not None:
                try:
                    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), size, size, True)
                    texture = Gdk.Texture.new_for_pixbuf(pixbuf)
                except Exception:
                    texture = None

            def apply_ui() -> bool:
                with self._lock:
                    targets = self._inflight.pop(cache_key, [])
                if texture is not None:
                    self._textures[cache_key] = texture
                    for target_slot in targets:
                        try:
                            swap(target_slot, texture)
                        except Exception:
                            pass
                return False

            GLib.idle_add(apply_ui)

        self._executor.submit(task)
