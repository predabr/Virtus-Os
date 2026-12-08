.PHONY: store hub installer welcome test check-build-deps iso iso-pack iso-update vm vm-disk

PYTHON := python3

store:
	$(PYTHON) apps/virtus-store/virtus_store.py

hub:
	$(PYTHON) apps/virtus-hub/virtus_hub.py

installer:
	$(PYTHON) apps/virtus-installer/virtus_installer.py

welcome:
	$(PYTHON) apps/virtus-welcome/virtus_welcome.py

test:
	@echo "==> Compilando arquivos Python..."
	$(PYTHON) -m py_compile \
		apps/common/virtus_ui.py \
		apps/common/virtus_ota.py \
		apps/virtus-store/flathub_api.py \
		apps/virtus-store/deb_backend.py \
		apps/virtus-store/catalog.py \
		apps/virtus-store/backend.py \
		apps/virtus-store/virtus_store.py \
		apps/virtus-hub/system_info.py \
		apps/virtus-hub/virtus_hub.py \
		apps/virtus-installer/disks.py \
		apps/virtus-installer/virtus_installer.py \
		apps/virtus-welcome/virtus_welcome.py
	@echo "==> Validando scripts shell..."
	bash -n build/build-iso.sh build/test-vm.sh build/virtus-update gaming/scripts/setup-gaming.sh apps/virtus-installer/install_backend.sh
	@echo "==> Validando SVGs em theme/..."
	$(PYTHON) -c "import pathlib, xml.etree.ElementTree as ET; files = sorted(pathlib.Path('theme').rglob('*.svg')); assert files; [ET.parse(f) for f in files]; print(f'{len(files)} SVGs validados')"
	@echo "==> Validando JSONs em theme/..."
	$(PYTHON) -c "import json, pathlib; files = sorted(pathlib.Path('theme').rglob('*.json')); assert files; [json.loads(f.read_text(encoding='utf-8')) for f in files]; print(f'{len(files)} JSONs validados')"
	@echo "==> Rodando smoke-test da Virtus Store..."
	$(PYTHON) apps/virtus-store/virtus_store.py --smoke-test
	@echo "==> Rodando smoke-test do Virtus Hub..."
	$(PYTHON) apps/virtus-hub/virtus_hub.py --smoke-test
	@echo "==> Rodando smoke-test do Virtus Installer..."
	$(PYTHON) apps/virtus-installer/virtus_installer.py --smoke-test
	@echo "==> Rodando smoke-test do Virtus Welcome (OOBE)..."
	$(PYTHON) apps/virtus-welcome/virtus_welcome.py --smoke-test
	@echo "Tudo verificado com sucesso!"

check-build-deps:
	@bash -c '\
	missing=(); \
	declare -A pkg_map=( \
		[debootstrap]=debootstrap \
		[xorriso]=xorriso \
		[mksquashfs]=squashfs-tools \
		[grub-mkrescue]=grub-pc-bin \
		[mformat]=mtools \
		[qemu-system-x86_64]=qemu-system-x86 \
		[qemu-img]=qemu-utils \
	); \
	for cmd in debootstrap xorriso mksquashfs grub-mkrescue mformat qemu-system-x86_64 qemu-img; do \
		if command -v "$$cmd" >/dev/null 2>&1; then \
			echo "[OK] $$cmd -> $$(command -v $$cmd)"; \
		else \
			echo "[FALTANDO] $$cmd"; \
			missing+=("$${pkg_map[$$cmd]}"); \
		fi; \
	done; \
	if [ -f /usr/share/OVMF/OVMF_CODE_4M.fd ] || [ -f /usr/share/OVMF/OVMF_CODE.fd ]; then \
		echo "[OK] ovmf (UEFI firmware)"; \
	else \
		echo "[FALTANDO] ovmf (UEFI firmware)"; \
		missing+=(ovmf); \
	fi; \
	if ! dpkg -s grub-efi-amd64-bin >/dev/null 2>&1; then \
		echo "[FALTANDO] grub-efi-amd64-bin (boot UEFI da ISO)"; \
		missing+=(grub-efi-amd64-bin); \
	else \
		echo "[OK] grub-efi-amd64-bin"; \
	fi; \
	if [ $${#missing[@]} -gt 0 ]; then \
		echo ""; \
		echo "Para instalar as dependencias de build/VM no Ubuntu:"; \
		echo "  sudo apt update && sudo apt install -y $${missing[*]}"; \
		exit 0; \
	else \
		echo ""; \
		echo "Todas as dependencias de build e VM estao instaladas!"; \
	fi'

iso:
	sudo ./build/build-iso.sh

iso-pack:
	sudo ./build/build-iso.sh --iso-only

iso-update:
	sudo ./build/build-iso.sh --resume-layers

vm:
	./build/test-vm.sh

vm-disk:
	./build/test-vm.sh --boot-disk
