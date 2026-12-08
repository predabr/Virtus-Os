# Virtus OS

> **Rápido. Minimalista. Plug-and-Play para Jogar e Criar.**

[![Ubuntu 26.04 LTS](https://img.shields.io/badge/Base-Ubuntu%2026.04%20LTS-6E4BFF?style=flat-square)](#arquitetura-do-projeto)
[![Desktop](https://img.shields.io/badge/Desktop-KDE%20Plasma%206%20%7C%20GNOME%20%7C%20Hyprland%20%7C%20XFCE%20%7C%20LXQt-2A2457?style=flat-square)](#multi-desktop-no-instalador)
[![Zero Snap](https://img.shields.io/badge/Snap-Bloqueado%20(100%25%20Flatpak%20%2B%20.deb)-12301F?style=flat-square)](#suite-de-apps-nativos)
[![Secure Boot](https://img.shields.io/badge/UEFI-Secure%20Boot%20%2F%20EAC%20Ready-30D158?style=flat-square)](#camada-gamer-plug-and-play)

**Virtus OS** é uma distribuição Linux construída sobre o **Ubuntu 26.04 LTS (`resolute`)**, unindo estética limpa **cosmic-indigo** inspirada no **LordOS** (`#0F0E1F` / `#6E4BFF`), controles de janela em bolinhas (**vermelho, amarelo e verde**), barra superior translúcida com dock centralizado, **Brave Browser** pré-instalado e **zero Snap** (via APT pinning).

---

## Destaques do Sistema

- **Visual Cosmic-Indigo Limpo (LordOS Inspired)**: tema unificado entre KDE Plasma 6 Wayland, apps nativos GTK4/Libadwaita, SDDM Frosted Glass e boot Plymouth.
- **Multi-Desktop no Instalador**: instale com o **KDE Plasma 6 Wayland** padrão offline ou escolha **GNOME 51**, **Hyprland**, **XFCE 4.20** ou **LXQt** diretamente na etapa *Ambiente Gráfico* do **Virtus Installer**.
- **Zero Snap • 100% Flatpak + `.deb`**: Snap bloqueado na raiz (`build/nosnap.pref`), repositório **Flathub** pré-configurado e suporte completo a pacotes `.deb` nativos.
- **Camada Gamer Plug-and-Play**: arquitetura `i386` habilitada, `gamemode`, `mangohud`, `gamescope`, `mesa-vulkan-drivers`, `zram-tools`, kernel sysctl (`vm.max_map_count`, `TCP BBR`), atalhos `PrintScreen` (**Spectacle**) e `Ctrl+Shift+Esc` (**Virtus Hub**).
- **UEFI Secure Boot (GRUB Assinado + Shim)**: pronto para jogos com anti-cheat compatível com UEFI/Secure Boot (como **Fortnite / EAC Linux v2** quando habilitado no firmware).

---

## Suite de Apps Nativos

1. **Virtus Store (`virtus-store`)** — Loja unificada com **Flathub API v2** + **46+ apps `.deb` curados** (incluindo **Luxmc** em destaque, Discord, Steam, Sober, Heroic), busca limpa e **Central de Atualizações** (APT do sistema/kernel + Flatpak + **OTA oficial via GitHub `predabr/Virtus-Os`**).
2. **Virtus Hub (`virtus-hub`)** — Central de controle e boas-vindas com **telemetria ao vivo (GPU-rendered Sparklines & Radial Gauges)**, **Gerenciador de Drivers GPU em 1 clique** (NVIDIA / Mesa Vulkan + teste `vulkaninfo`), **MangoHud Studio**, **Kit Gamer** e alternador instantâneo de layouts da área de trabalho.
3. **Virtus Installer (`virtus-installer`)** — Instalador ilustrado de **6 passos** com prévia interativa do desktop (*Testar Virtus OS*), seleção de **5 ambientes gráficos**, particionamento GPT/EFI (`ext4` ou `Btrfs`), log ao vivo e backend real para Live ISO (`install_backend.sh`).
4. **Virtus Welcome (`virtus-welcome`)** — Assistente de primeiro boot (OOBE) para escolha de layout, cor de destaque e abertura rápida dos apps essenciais.

---

## Arquitetura do Projeto

```text
virtus-os/
├── apps/
│   ├── common/            # Design system Virtus (CSS LordOS cosmic-indigo, gráficos Gsk, OTA GitHub)
│   ├── virtus-store/      # Loja Flathub + .deb + Luxmc + Central de Atualizações
│   ├── virtus-hub/        # Telemetria, Drivers GPU 1-clique, MangoHud Studio, Kit Gamer e Layouts
│   ├── virtus-installer/  # Instalador GTK4/Libadwaita de 6 passos (Multi-DE + GPT/EFI backend)
│   └── virtus-welcome/    # Assistente de boas-vindas (OOBE) no primeiro boot
├── theme/
│   ├── assets/            # Wallpaper oficial virtus-wallpaper.png e showcase
│   ├── icons/             # Logo Virtus OS (PNG/SVG) e ícones 100% locais em theme/icons/apps/
│   ├── plasma/            # Color scheme VirtusDark, Aurorae (bolinhas), Look-and-Feel e layout
│   ├── skel/              # Atalhos globais, KWin Overview na tecla Super, GTK3/4 e Brave
│   ├── plymouth/          # Splash de boot minimalista (logo.png + script)
│   └── sddm/              # Tela de login frosted glass com seletor de sessão (Multi-DE)
├── gaming/
│   ├── packages-apt.list  # Stack Plasma + drivers + gaming + Spectre/Spectacle + bootloader
│   ├── packages-flatpak.list
│   ├── sysctl/            # Tuning de rede e memória para jogos
│   ├── gamemode/          # Perfil Feral GameMode
│   └── scripts/           # Setup gamer no chroot e helper virtus-gpu-setup
├── build/
│   ├── config.env         # Versão, codinome Ubuntu e identificador da ISO
│   ├── nosnap.pref        # Bloqueio do snapd via APT pinning
│   ├── virtus-update      # Utilitário CLI de atualização OTA via GitHub
│   ├── build-iso.sh       # Gerador automatizado da ISO + SHA256SUMS
│   └── test-vm.sh         # Executa a ISO ou disco instalado em QEMU/KVM (OVMF UEFI)
└── Makefile
```

---

## Testar os Apps Diretamente no Host

```bash
# Abrir os apps nativos localmente
make store
make hub
make installer
make welcome

# Rodar suíte de validação completa (py_compile, bash -n, SVGs, JSONs e smoke-tests GTK4)
make test
```

---

## Gerar a ISO Bootável e Testar na VM

1. Verifique as dependências necessárias para build e VM:
   ```bash
   make check-build-deps
   ```
2. Gere a ISO completa do zero (`dist/virtus-os-0.1.0-amd64.iso` + `dist/SHA256SUMS`):
   ```bash
   make iso
   ```
   *(Para atualizar apenas camadas de tema/apps/pacotes reaproveitando o `work/chroot` existente, use `make iso-update`.)*
3. Teste a ISO na máquina virtual QEMU/KVM com UEFI:
   ```bash
   make vm
   ```
4. Após instalar no disco virtual dentro da VM, inicie diretamente do sistema instalado:
   ```bash
   make vm-disk
   ```

---

## Gravar em um Pendrive (Instalação Real)

Antes de gravar, valide a integridade do arquivo baixado usando o `SHA256SUMS`:

```bash
sha256sum -c dist/SHA256SUMS
```

Depois escolha uma das opções abaixo:

- **Ventoy (Recomendado)**: copie `virtus-os-0.1.0-amd64.iso` para o pendrive formatado com Ventoy e dê boot pelo menu UEFI.
- **BalenaEtcher**: selecione a ISO, escolha seu pendrive e clique em *Flash!*.
- **Terminal Linux (`dd`)**: substitua `/dev/sdX` pelo dispositivo correto do seu pendrive:
  ```bash
  sudo dd bs=4M if=dist/virtus-os-0.1.0-amd64.iso of=/dev/sdX conv=fsync oflag=direct status=progress
  ```

---

## Atualizações OTA (Over-The-Air)

Com o sistema instalado, mantenha aplicativos, drivers e camadas Virtus atualizados pela **Virtus Store → Atualizações** ou pelo terminal:

```bash
sudo virtus-update --check
sudo virtus-update
```

Repositório oficial: **https://github.com/predabr/Virtus-Os**
