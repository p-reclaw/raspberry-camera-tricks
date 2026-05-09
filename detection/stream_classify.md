# stream_classify.py

Skrypt odczytuje strumień wideo (kamera lub plik) i klasyfikuje każdą klatkę wytrenowanym modelem MobileNet. Dla każdej klatki na standardowe wyjście (`stdout`) wypisywana jest wartość:

- **`1`** – wykryto poprawnie ułożony talerz (`correct_plate`) z wystarczającą pewnością,
- **`0`** – dowolna inna klasa lub pewność modelu poniżej progu.

Opcjonalnie wyświetlane jest podgląd na żywo z nałożoną etykietą i wykresem słupkowym prawdopodobieństw.

---

## Wymagania

```
pip install opencv-python torch torchvision Pillow timm
```

Szczegółowa lista zależności znajduje się w pliku `requirements-stream-classify.txt`.

---

## Użycie

```bash
python stream_classify.py [opcje]
```

### Przykłady

```bash
# domyślna kamera (indeks 0)
python stream_classify.py

# druga kamera
python stream_classify.py --source 1

# plik wideo
python stream_classify.py --source sciezka/do/wideo.mp4

# inny model
python stream_classify.py --model mobilenetv4_plate.pt

# bez okna podglądu
python stream_classify.py --no_preview

# minimalny próg pewności 60 %
python stream_classify.py --threshold 0.6

# przetwarzaj co 3. klatkę (szybsze działanie)
python stream_classify.py --skip 3
```

---

## Opcje

| Opcja | Domyślnie | Opis |
|---|---|---|
| `--source <źródło>` | `0` | Indeks kamery (`0`, `1`, …) lub ścieżka do pliku wideo. |
| `--model <ścieżka>` | `mobilenet_plate.pt` | Ścieżka do wytrenowanego checkpointu `.pt`. |
| `--threshold <wartość>` | `0.5` | Minimalny poziom pewności (0–1), przy którym wynik klasyfikacji `correct_plate` daje `1` na wyjściu. |
| `--no_preview` | `false` | Wyłącza okno podglądu wideo. Przydatne w trybie bezgłowym (headless). |
| `--skip <N>` | `1` | Przetwarza co N-tą klatkę. `1` oznacza każdą klatkę; `3` oznacza co trzecią – zmniejsza obciążenie CPU/GPU. |

---

## Wyjście

Skrypt wypisuje `0` lub `1` dla każdej **przetworzonej** klatki (z uwzględnieniem `--skip`). Dane można przekierować do innego procesu lub pliku:

```bash
python stream_classify.py --source wideo.mp4 > wyniki.txt
```

---

## Podgląd na żywo

Jeśli okno podglądu jest włączone:

- Górny pasek pokazuje aktualną klasę i pewność modelu.
- Wykres słupkowy wyświetla prawdopodobieństwa dla wszystkich klas.
- Naciśnij **Q**, aby zakończyć działanie skryptu.

Jeśli OpenCV zainstalowany jest w wersji bez GUI (`opencv-python-headless`), podgląd zostanie automatycznie wyłączony z komunikatem ostrzegawczym.

---
