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

# Uzycie

Musimy uruchomic skrypty:
- `stream_classify-new.py`   - na raspberry 
  - dokonuje przetwarzania obrazu 
  - wykrywa i klasyfikuje obiekty
  - obsluguje wyjscie:
    - wypisuje na konsole stan detekcji (0 lub 1)
    - zapisuje stan detekcji do pliku `/tmp/detected_plate` poprzez nadpisanie - w ten sposob w pliku zawsze znajduje sie wylacznie jedna wartosc (0 lub 1) ktora wskazuje stan wykrycia
    - wysyla obraz przez udp do dowolnego hosta w sieci
- `watch_detected_plate.py` - na raspberry
  - odczytuje stan pliku `/tmp/deteted_plate`
  - moze zawierac dowolna inna implementacje
  - <span style="color:red"><strong>jest stworzony by w nim znalazla sie obsluga komunikacji z urzadzeniem docelowym</strong></span>
- (opcjonalnie) `receive-gst.py` - na dowolnym hoscie
  - odczytuje obraz wyslany przez `stream_classify-new.py`
  - wyswietla obraz na ekranie
  - stworzony do celow debugowania

![Diagram przeplywu](diagram.png)

Na raspberry:
```bash
pi@raspberrypi:~ $ cd raspberry-camera-tricks/detection/
pi@raspberrypi:~/raspberry-camera-tricks/detection $ ./watch_detected_plate.py
```

Na raspberry:
```bash
pi@raspberrypi:~ $ cd raspberry-camera-tricks/detection/
pi@raspberrypi:~/raspberry-camera-tricks/detection $ ./stream_classify-new.py \
        --source rpicam \
        --width 1280 \
        --height 720 \
        --framerate 10 \
        --host 192.168.0.103 \
        --udp_port 5000 \
        --no_preview
```

Na laptopie:
```bash
user@laptop:~ $ cd raspberry-camera-tricks/
user@laptop:~/raspberry-camera-tricks/ $ ./receive-gst.sh
```