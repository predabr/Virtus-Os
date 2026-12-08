"""Official Virtus OS OTA updater backed by GitHub releases/commits (predabr/Virtus-Os)."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import shutil
import subprocess
import threading
from typing import Callable
import urllib.error
import urllib.request

from gi.repository import GLib

GITHUB_REPO = "predabr/Virtus-Os"
GITHUB_URL = f"https://github.com/{GITHUB_REPO}"
API_BASE = f"https://api.github.com/repos/{GITHUB_REPO}"
SYSTEM_VERSION_FILE = Path("/opt/virtus/VERSION")
REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class OtaCheckResult:
    status: str  # "up_to_date" | "update_available" | "repo_not_public" | "offline"
    local_version: str
    remote_version: str
    title: str
    detail: str
    download_url: str
    update_available: bool


def get_local_version() -> str:
    """Read installed Virtus OS version or fallback to repo config/git commit."""
    if SYSTEM_VERSION_FILE.exists():
        try:
            v = SYSTEM_VERSION_FILE.read_text(encoding="utf-8").strip()
            if v:
                return v
        except OSError:
            pass

    os_ver = "0.1.0"
    cfg = REPO_ROOT / "build" / "config.env"
    if cfg.exists():
        for ln in cfg.read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.startswith("OS_VERSION="):
                os_ver = ln.split("=", 1)[1].strip().strip('"').strip("'")
                break

    git_bin = shutil.which("git")
    if git_bin and (REPO_ROOT / ".git").exists():
        try:
            p = subprocess.run(
                [git_bin, "-C", str(REPO_ROOT), "rev-parse", "--short", "HEAD"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if p.returncode == 0 and p.stdout.strip():
                return f"{os_ver} ({p.stdout.strip()})"
        except Exception:
            pass

    return os_ver


def _fetch_json(url: str) -> tuple[int, dict | None]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "VirtusOS-OTA/0.1",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as he:
        return he.code, None
    except Exception:
        return 0, None


def check_ota_sync() -> OtaCheckResult:
    """Check predabr/Virtus-Os GitHub releases or main/master branch synchronously."""
    local_ver = get_local_version()

    code, rel = _fetch_json(f"{API_BASE}/releases/latest")
    if code == 200 and isinstance(rel, dict) and rel.get("tag_name"):
        tag = str(rel["tag_name"]).lstrip("v").strip()
        tar_url = str(rel.get("tarball_url") or f"{GITHUB_URL}/archive/refs/tags/{rel['tag_name']}.tar.gz")
        is_new = tag != local_ver.split()[0] and tag != local_ver
        return OtaCheckResult(
            status="update_available" if is_new else "up_to_date",
            local_version=local_ver,
            remote_version=tag,
            title="Nova atualização oficial do Virtus OS!" if is_new else "Virtus OS está na última release",
            detail=f"Canal: {GITHUB_REPO} • Instalado: {local_ver} • GitHub: v{tag}",
            download_url=tar_url,
            update_available=is_new,
        )

    for branch in ("main", "master"):
        b_code, commit = _fetch_json(f"{API_BASE}/commits/{branch}")
        if b_code == 200 and isinstance(commit, dict) and commit.get("sha"):
            sha = str(commit["sha"])[:7]
            tar_url = f"https://codeload.github.com/{GITHUB_REPO}/tar.gz/refs/heads/{branch}"
            is_new = sha not in local_ver
            return OtaCheckResult(
                status="update_available" if is_new else "up_to_date",
                local_version=local_ver,
                remote_version=sha,
                title="Atualização disponível via GitHub!" if is_new else "Virtus OS sincronizado com o GitHub",
                detail=f"Canal: {GITHUB_REPO} ({branch}) • Local: {local_ver} • Remoto: {sha}",
                download_url=tar_url,
                update_available=is_new,
            )

    if code in (401, 403, 404):
        return OtaCheckResult(
            status="repo_not_public",
            local_version=local_ver,
            remote_version="-",
            title="Canal GitHub conectado (aguardando primeiro push)",
            detail=f"Repositório {GITHUB_REPO} ainda privado ou sem commits — deixe público e dê push para ativar OTA automático.",
            download_url="",
            update_available=False,
        )

    return OtaCheckResult(
        status="offline",
        local_version=local_ver,
        remote_version="-",
        title="Sem conexão ao verificar canal OTA",
        detail=f"Versão local: {local_ver} • Fonte configurada: {GITHUB_REPO}",
        download_url="",
        update_available=False,
    )


def check_ota_async(callback: Callable[[OtaCheckResult], None]) -> None:
    def worker() -> None:
        res = check_ota_sync()
        GLib.idle_add(callback, res)

    threading.Thread(target=worker, daemon=True).start()


def apply_ota_async(
    download_url: str,
    remote_version: str,
    on_done: Callable[[bool, str], None],
) -> None:
    """Download and apply Virtus OS apps/themes from GitHub via pkexec virtus-update."""

    def worker() -> None:
        pk = shutil.which("pkexec")
        updater = shutil.which("virtus-update")
        if not updater:
            local_script = REPO_ROOT / "build" / "virtus-update"
            if local_script.exists():
                updater = str(local_script)

        if not pk or not updater:
            GLib.idle_add(on_done, False, "Utilitário virtus-update/pkexec indisponível.")
            return

        cmd = [pk, updater]
        if download_url:
            cmd.extend(["--url", download_url])
        if remote_version:
            cmd.extend(["--version", remote_version])

        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
            if proc.returncode == 0:
                GLib.idle_add(on_done, True, f"Virtus OS atualizado para {remote_version or 'última versão'}!")
            else:
                lines = [l.strip() for l in (proc.stderr or proc.stdout).splitlines() if l.strip()]
                GLib.idle_add(on_done, False, lines[-1] if lines else "Atualização OTA cancelada ou falhou.")
        except Exception as exc:
            GLib.idle_add(on_done, False, str(exc))

    threading.Thread(target=worker, daemon=True).start()
