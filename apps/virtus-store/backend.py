"""Non-blocking Flatpak backend for Virtus Store."""

from __future__ import annotations

import shutil
import subprocess
import threading
from dataclasses import dataclass
from typing import Callable

from gi.repository import GLib


@dataclass(frozen=True)
class InstalledAppInfo:
    id: str
    name: str
    version: str


@dataclass(frozen=True)
class PendingUpdateInfo:
    id: str
    name: str
    version: str


class FlatpakBackend:
    """Thin async wrapper around the `flatpak` CLI."""

    def __init__(self) -> None:
        self.flatpak_bin = shutil.which("flatpak")

    @property
    def available(self) -> bool:
        return self.flatpak_bin is not None

    def list_installed_async(
        self,
        callback: Callable[[dict[str, InstalledAppInfo], str | None], None],
    ) -> None:
        def worker() -> None:
            if not self.flatpak_bin:
                GLib.idle_add(callback, {}, "Flatpak não encontrado neste sistema.")
                return
            try:
                proc = subprocess.run(
                    [self.flatpak_bin, "list", "--app", "--columns=application,name,version"],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )
                if proc.returncode != 0:
                    err = proc.stderr.strip() or "Falha ao listar apps Flatpak."
                    GLib.idle_add(callback, {}, err)
                    return
                installed: dict[str, InstalledAppInfo] = {}
                for line in proc.stdout.splitlines():
                    parts = line.split("\t")
                    app_id = parts[0].strip() if parts else ""
                    if not app_id:
                        continue
                    name = parts[1].strip() if len(parts) > 1 and parts[1].strip() else app_id
                    version = parts[2].strip() if len(parts) > 2 else ""
                    installed[app_id] = InstalledAppInfo(id=app_id, name=name, version=version)
                GLib.idle_add(callback, installed, None)
            except Exception as exc:
                GLib.idle_add(callback, {}, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def list_updates_async(
        self,
        callback: Callable[[list[PendingUpdateInfo], str | None], None],
    ) -> None:
        def worker() -> None:
            if not self.flatpak_bin:
                GLib.idle_add(callback, [], "Flatpak indisponível.")
                return
            try:
                proc = subprocess.run(
                    [self.flatpak_bin, "remote-ls", "--updates", "--app", "--columns=application,name,version"],
                    capture_output=True,
                    text=True,
                    timeout=25,
                    check=False,
                )
                if proc.returncode != 0:
                    GLib.idle_add(callback, [], None)
                    return
                updates: list[PendingUpdateInfo] = []
                for line in proc.stdout.splitlines():
                    parts = line.split("\t")
                    app_id = parts[0].strip() if parts else ""
                    if not app_id:
                        continue
                    name = parts[1].strip() if len(parts) > 1 and parts[1].strip() else app_id
                    version = parts[2].strip() if len(parts) > 2 else ""
                    updates.append(PendingUpdateInfo(id=app_id, name=name, version=version))
                GLib.idle_add(callback, updates, None)
            except Exception as exc:
                GLib.idle_add(callback, [], str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def update_all_async(self, on_done: Callable[[bool, str], None]) -> None:
        def worker() -> None:
            if not self.flatpak_bin:
                GLib.idle_add(on_done, False, "Flatpak não encontrado.")
                return
            try:
                proc = subprocess.run(
                    [self.flatpak_bin, "update", "-y", "--noninteractive"],
                    capture_output=True,
                    text=True,
                    timeout=900,
                    check=False,
                )
                if proc.returncode == 0:
                    GLib.idle_add(on_done, True, "Todos os aplicativos foram atualizados!")
                else:
                    msg = proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "Erro ao atualizar."
                    GLib.idle_add(on_done, False, msg)
            except Exception as exc:
                GLib.idle_add(on_done, False, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def install_app_async(self, app_id: str, on_done: Callable[[bool, str], None]) -> None:
        def worker() -> None:
            if not self.flatpak_bin:
                GLib.idle_add(on_done, False, "Flatpak não encontrado.")
                return
            try:
                proc = subprocess.run(
                    [self.flatpak_bin, "install", "-y", "--noninteractive", "flathub", app_id],
                    capture_output=True,
                    text=True,
                    timeout=900,
                    check=False,
                )
                if proc.returncode == 0:
                    GLib.idle_add(on_done, True, f"{app_id} instalado com sucesso!")
                else:
                    msg = proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "Erro na instalação."
                    GLib.idle_add(on_done, False, msg)
            except Exception as exc:
                GLib.idle_add(on_done, False, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def uninstall_app_async(self, app_id: str, on_done: Callable[[bool, str], None]) -> None:
        def worker() -> None:
            if not self.flatpak_bin:
                GLib.idle_add(on_done, False, "Flatpak não encontrado.")
                return
            try:
                proc = subprocess.run(
                    [self.flatpak_bin, "uninstall", "-y", "--noninteractive", app_id],
                    capture_output=True,
                    text=True,
                    timeout=300,
                    check=False,
                )
                if proc.returncode == 0:
                    GLib.idle_add(on_done, True, f"{app_id} removido.")
                else:
                    msg = proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "Erro ao remover."
                    GLib.idle_add(on_done, False, msg)
            except Exception as exc:
                GLib.idle_add(on_done, False, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def launch_app(self, app_id: str) -> tuple[bool, str]:
        if not self.flatpak_bin:
            return False, "Flatpak não encontrado."
        try:
            subprocess.Popen(
                [self.flatpak_bin, "run", app_id],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return True, f"Abrindo {app_id}..."
        except Exception as exc:
            return False, str(exc)
