# Instalacja

Rekomendowana procedura instalacji ze wzgledu na:
- ograniczone miejsce na dysku
- koniecznosc podmiany pakietu pytorch (niepoprawna wersja w repozytorium uniemozliwia detekcje celu)

```bash
# Part 1 - for installation don't use limitted /tmp, instead install through /
mkdir -p /mnt/usb/pip-cache /mnt/usb/pip-tmp

TMPDIR=/mnt/usb/pip-tmp \
PIP_CACHE_DIR=/mnt/usb/pip-cache \
python3 -m pip install opencv-python torch torchvision Pillow timm
```

```Bash
# Part 2 - replace pytorch with CPU-only implementation as Raspberry does not have nvidia GPU
pip uninstall -y torch torchvision torchaudio
pip cache purge

pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu --break-system-packages
```

