"""
stream_classify.py

Read a video stream (webcam or file), classify each frame with the trained
plate model, and print 1 (correct_plate) or 0 (anything else) to stdout.

Optional live preview window shows the frame with the prediction overlaid.

Usage:
    python stream_classify.py                          # webcam 0
    python stream_classify.py --source 1               # webcam 1
    python stream_classify.py --source video.mp4       # video file
    python stream_classify.py --model mobilenetv4_plate.pt
    python stream_classify.py --no_preview             # suppress window
    python stream_classify.py --threshold 0.6          # min confidence to output 1

Dependencies:
    pip install opencv-python
"""

import argparse
import sys
from pathlib import Path

import cv2
import torch
import torch.nn.functional as F
from PIL import Image
from torchvision import models, transforms

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD  = [0.229, 0.224, 0.225]
DEFAULT_INPUT_SIZE = 224


def load_model(model_path: Path, device: torch.device):
    checkpoint = torch.load(model_path, map_location=device)
    import torch.nn as nn

    num_classes = checkpoint["num_classes"]
    model = models.mobilenet_v3_small()
    in_features = model.classifier[-1].in_features
    model.classifier[-1] = nn.Linear(in_features, num_classes)
    model.load_state_dict(checkpoint["model_state_dict"])
    mean = checkpoint.get("imagenet_mean", IMAGENET_MEAN)
    std  = checkpoint.get("imagenet_std",  IMAGENET_STD)
    size = checkpoint.get("input_size", DEFAULT_INPUT_SIZE)
    tf = transforms.Compose([
        transforms.Resize(size + 32),
        transforms.CenterCrop(size),
        transforms.ToTensor(),
        transforms.Normalize(mean, std),
    ])
    print("Loaded MobileNetV3-Small")

    model.to(device).eval()
    classes = checkpoint["classes"]
    return model, tf, classes


@torch.no_grad()
def classify_frame(bgr_frame, model, tf, device):
    """Return (label_str, confidence, probs_tensor) for one BGR frame."""
    rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
    pil = Image.fromarray(rgb)
    tensor = tf(pil).unsqueeze(0).to(device)
    logits = model(tensor)
    probs  = F.softmax(logits, dim=1)[0]
    idx    = probs.argmax().item()
    return idx, probs[idx].item(), probs


def draw_overlay(frame, label: str, confidence: float, output_val: int, classes, probs):
    h, w = frame.shape[:2]
    colour = (0, 220, 0) if output_val == 1 else (0, 60, 220)

    # Main label banner
    cv2.rectangle(frame, (0, 0), (w, 50), (0, 0, 0), -1)
    text = f"{'[1] ' if output_val == 1 else '[0] '}{label}  {confidence*100:.1f}%"
    cv2.putText(frame, text, (10, 35),
                cv2.FONT_HERSHEY_SIMPLEX, 1.0, colour, 2, cv2.LINE_AA)

    # Mini bar chart for all classes
    bar_x, bar_y = 10, 60
    bar_h = 18
    bar_max_w = 220
    for i, cls in enumerate(classes):
        p = probs[i].item()
        bar_w = int(p * bar_max_w)
        c = (0, 200, 0) if cls == "correct_plate" else (180, 180, 180)
        cv2.rectangle(frame, (bar_x, bar_y + i * (bar_h + 4)),
                      (bar_x + bar_w, bar_y + i * (bar_h + 4) + bar_h), c, -1)
        cv2.putText(frame, f"{cls} {p*100:.0f}%",
                    (bar_x + bar_max_w + 5, bar_y + i * (bar_h + 4) + bar_h - 3),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, (220, 220, 220), 1, cv2.LINE_AA)

    return frame


def main():
    parser = argparse.ArgumentParser(
        description="Classify video stream frames → 1 (correct_plate) or 0 (other)"
    )
    parser.add_argument("--source",    default="0",
                        help="Camera index (0, 1, …) or path to a video file")
    parser.add_argument("--model",     default="mobilenet_plate.pt",
                        help="Path to the trained .pt checkpoint")
    parser.add_argument("--threshold", type=float, default=0.5,
                        help="Minimum confidence for correct_plate to output 1 (default: 0.5)")
    parser.add_argument("--no_preview", action="store_true",
                        help="Disable the live preview window")
    parser.add_argument("--skip",      type=int, default=1,
                        help="Process every Nth frame (default: 1 = every frame)")
    args = parser.parse_args()

    model_path = Path(args.model)
    if not model_path.exists():
        sys.exit(f"ERROR: model not found: {model_path}")

    try:
        source = int(args.source)
    except ValueError:
        source = args.source
        if not Path(source).exists():
            sys.exit(f"ERROR: video file not found: {source}")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device : {device}")

    model, tf, classes = load_model(model_path, device)

    if "correct_plate" not in classes:
        sys.exit(f"ERROR: 'correct_plate' not in model classes: {classes}")
    correct_plate_idx = classes.index("correct_plate")

    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        sys.exit(f"ERROR: could not open source: {source}")

    if not args.no_preview:
        test_frame = cap.read()[1]
        if test_frame is not None:
            try:
                cv2.imshow("test", test_frame)
                cv2.waitKey(1)
                cv2.destroyAllWindows()
            except cv2.error:
                print("WARNING: OpenCV has no GUI support (headless build). "
                      "Preview disabled. Install opencv-python (not headless) "
                      "to enable it.", file=sys.stderr)
                args.no_preview = True
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    print(f"Classes : {classes}")
    print(f"Threshold for output=1 : {args.threshold}")
    print("Press Q to quit.\n")

    frame_num = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            frame_num += 1
            if frame_num % args.skip != 0:
                continue

            idx, confidence, probs = classify_frame(frame, model, tf, device)
            label = classes[idx]

            # Output 1 only when model detects a correctly placed plate AND confidence ≥ threshold
            output_val = 1 if (idx == correct_plate_idx and confidence >= args.threshold) else 0

            print(output_val, flush=True)

            if not args.no_preview:
                draw_overlay(frame, label, confidence, output_val, classes, probs)
                try:
                    cv2.imshow("Plate classifier  (Q to quit)", frame)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
                except cv2.error:
                    args.no_preview = True

    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        try:
            cv2.destroyAllWindows()
        except cv2.error:
            pass
        print("\nStopped.", file=sys.stderr)


if __name__ == "__main__":
    main()
