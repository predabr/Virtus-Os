"""Navigation structure and fallback curated catalog for Virtus Store."""

from __future__ import annotations

from dataclasses import dataclass

from flathub_api import AppSummary


@dataclass(frozen=True)
class NavSection:
    id: str
    label: str
    icon_name: str
    flathub_kind: str  # "explore" | "collection" | "category" | "deb" | "local"
    flathub_key: str


TOP_SECTIONS: tuple[NavSection, ...] = (
    NavSection("explore", "Explorar", "explore-symbolic", "explore", "popular"),
    NavSection("trending", "Em Destaque", "starred-symbolic", "collection", "trending"),
    NavSection("games", "Jogos", "input-gaming-symbolic", "category", "Game"),
    NavSection("deb", "Pacotes .deb", "package-x-generic-symbolic", "deb", "apt"),
    NavSection("productivity", "Produtividade", "x-office-document-symbolic", "category", "Office"),
    NavSection("development", "Desenvolvimento", "applications-engineering-symbolic", "category", "Development"),
    NavSection("network", "Comunicação", "network-workgroup-symbolic", "category", "Network"),
    NavSection("media", "Mídia & Criação", "applications-multimedia-symbolic", "category", "AudioVideo"),
)

BOTTOM_SECTIONS: tuple[NavSection, ...] = (
    NavSection("manage", "Gerenciar", "view-list-symbolic", "local", "manage"),
    NavSection("updates", "Atualizações", "software-update-available-symbolic", "local", "updates"),
    NavSection("about", "Sobre", "help-about-symbolic", "local", "about"),
)

# Real logos displayed on the Hero Banner tiles (right side): Steam, Luxmc, Sober
HERO_LOGO_IDS: tuple[str, ...] = (
    "com.valvesoftware.Steam",
    "luxmc",
    "org.vinegarhq.Sober",
)

# Featured widescreen screenshot showcase strip ("Tudo para a sua noite de Jogo")
GAME_NIGHT_IDS: tuple[tuple[str, str, str], ...] = (
    ("com.valvesoftware.Steam", "Steam", "Sua biblioteca inteira com Proton"),
    ("luxmc", "Luxmc • Minecraft", "Seu launcher Linux-first para Minecraft"),
    ("com.play0ad.zeroad", "0 A.D.", "Estratégia em tempo real em 3D"),
)

# Immediate fallback apps with real Flathub IDs and icon URLs for offline/cold-start/smoke-test
FALLBACK_APPS: tuple[AppSummary, ...] = (
    AppSummary(
        id="com.valvesoftware.Steam",
        name="Steam",
        summary="Plataforma líder para PC Gaming com Steam Play e Proton integrados.",
        developer="Valve Corporation",
        icon_url="https://dl.flathub.org/media/com/valvesoftware/Steam/71bd4338705ac5f74c133bfbaacaa3d8/icons/128x128/com.valvesoftware.Steam.png",
        verified=True,
        categories=("Game",),
    ),
    AppSummary(
        id="org.vinegarhq.Sober",
        name="Sober (Roblox)",
        summary="Rode Roblox no Linux com alto desempenho, controles e áudio no Wayland.",
        developer="VinegarHQ & Sober contributors",
        icon_url="https://dl.flathub.org/media/org/vinegarhq/Sober/c03b22f4ee6abe2a92b5ab30186843ca/icons/128x128/org.vinegarhq.Sober.png",
        verified=True,
        categories=("Game",),
    ),
    AppSummary(
        id="com.heroicgameslauncher.hgl",
        name="Heroic Games Launcher",
        summary="Jogue sua biblioteca da Epic Games, GOG e Amazon Games com Proton.",
        developer="Heroic Games Launcher",
        icon_url="https://dl.flathub.org/media/com/heroicgameslauncher/hgl/b85d8b8f75c252861e0ece233bf08af5/icons/128x128/com.heroicgameslauncher.hgl.png",
        verified=True,
        categories=("Game",),
    ),
    AppSummary(
        id="net.lutris.Lutris",
        name="Lutris",
        summary="Gerenciador universal para Battle.net, EA App, Ubisoft e clássicos.",
        developer="Lutris",
        icon_url="https://dl.flathub.org/media/net/lutris/Lutris/741b323ee7610675b78dd1ebd58d9503/icons/128x128/net.lutris.Lutris.png",
        verified=True,
        categories=("Game",),
    ),
    AppSummary(
        id="com.discordapp.Discord",
        name="Discord",
        summary="Chat de voz, vídeo e comunidades para suas sessões multiplayer.",
        developer="Discord",
        icon_url="https://dl.flathub.org/media/com/discordapp/Discord/93cd974ef40bf8a3eafeec12f4123728/icons/128x128/com.discordapp.Discord.png",
        verified=True,
        categories=("Network",),
    ),
    AppSummary(
        id="dev.vencord.Vesktop",
        name="Vesktop",
        summary="Cliente Discord rápido com compartilhamento de áudio nativo no Wayland.",
        developer="Vencord",
        icon_url="https://dl.flathub.org/media/dev/vencord/Vesktop/1d65969ea2a9bc5eff5f8f5514545a2d/icons/128x128/dev.vencord.Vesktop.png",
        verified=True,
        categories=("Network",),
    ),
    AppSummary(
        id="org.libretro.RetroArch",
        name="RetroArch",
        summary="Emulador tudo-em-um com shaders CRT, baixa latência e conquistas.",
        developer="Libretro",
        icon_url="https://dl.flathub.org/media/org/libretro/RetroArch/3ee0774bac871b4ff7a8a6927c43b394/icons/128x128/org.libretro.RetroArch.png",
        verified=True,
        categories=("Game",),
    ),
    AppSummary(
        id="com.obsproject.Studio",
        name="OBS Studio",
        summary="Grave e faça lives em 60fps com aceleração de hardware NVENC/VAAPI.",
        developer="OBS Project",
        icon_url="https://dl.flathub.org/media/com/obsproject/Studio/96d6415bfdde18eb1806407f2d4bb361/icons/128x128/com.obsproject.Studio.png",
        verified=True,
        categories=("AudioVideo",),
    ),
    AppSummary(
        id="org.mozilla.firefox",
        name="Firefox",
        summary="Navegador rápido e privado mantido pela Mozilla.",
        developer="Mozilla",
        icon_url="https://dl.flathub.org/media/icons/128x128/org.mozilla.firefox.png",
        verified=True,
        categories=("Network",),
    ),
    AppSummary(
        id="org.telegram.desktop",
        name="Telegram",
        summary="Mensageiro leve, sincronizado na nuvem e ultrarrápido.",
        developer="Telegram FZ-LLC",
        icon_url="https://dl.flathub.org/media/org/telegram/desktop/d6457f35d27c604157a8a632996538723/icons/128x128/org.telegram.desktop.png",
        verified=True,
        categories=("Network",),
    ),
    AppSummary(
        id="com.spotify.Client",
        name="Spotify",
        summary="Músicas e podcasts para ouvir enquanto joga.",
        developer="Spotify",
        icon_url="https://dl.flathub.org/media/com/spotify/Client/2be38d678bbcc0e04cec0c19c60a80fe/icons/128x128/com.spotify.Client.png",
        verified=False,
        categories=("AudioVideo",),
    ),
    AppSummary(
        id="com.play0ad.zeroad",
        name="0 A.D.",
        summary="Estratégia em tempo real histórica com gráficos 3D detalhados.",
        developer="Wildfire Games",
        icon_url="https://dl.flathub.org/media/com/play0ad/zeroad/fc68768a9464543510de651f0390401c/icons/128x128/com.play0ad.zeroad.png",
        verified=True,
        categories=("Game",),
    ),
)

FALLBACK_BY_ID: dict[str, AppSummary] = {app.id: app for app in FALLBACK_APPS}
