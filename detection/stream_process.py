#/bin/python3
"""
stream_classify.py

Read a video stream (webcam, file, GStreamer pipeline, or UDP/RTP stream),
classify each frame with the trained plate model, and print 1 (correct_plate)
or 0 (anything else) to stdout.

Optional live preview window shows the frame with the prediction overlaid.
Optional UDP streaming sends the annotated or raw frames to a remote host
via GStreamer/RTP so a receiver can display them.

Usage:
    python stream_classify.py                          # webcam 0
    python stream_classify.py --source 1               # webcam 1
    python stream_classify.py --source video.mp4       # video file
    python stream_classify.py --source "libcamerasrc ! video/x-raw,width=1280,height=720,framerate=30/1 ! videoconvert ! appsink"
    python stream_classify.py --model mobilenetv4_plate.pt
    python stream_classify.py --no_preview             # suppress window
    python stream_classify.py --threshold 0.6          # min confidence to output 1
    python stream_classify.py --skip 3                 # process every 3rd frame
    python stream_classify.py --udp-host 192.168.0.103 # stream output over UDP
    python stream_classify.py --udp-host 192.168.0.103 --udp-port 5000 --send-overlay

Dependencies:
    pip install opencv-python torch torchvision Pillow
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
IMAGENET_STD = [0.229, 0.224, 0.225]
DEFAULT_INPUT_SIZE = 224


def load_model(model_path: Path, device: torch.device):
    """Load the trained MobileNetV3-Small checkpoint."""
    checkpoint = torch.load(model_path, map_location=device)
    import torch.nn as nn

    num_classes = checkpoint["num_classes"]
    model = models.mobilenet_v3_small()
    in_features = model.classifier[-1].in_features
    model.classifier[-1] = nn.Linear(in_features, num_classes)
    model.load_state_dict(checkpoint["model_state_dict"])
    mean = checkpoint.get("imagenet_mean", IMAGENET_MEAN)
    std = checkpoint.get("imagenet_std", IMAGENET_STD)
    size = checkpoint.get("input_size", DEFAULT_INPUT_SIZE)
    tf = transforms.Compose([
        transforms.Resize(size + 32),
        transforms.CenterCrop(size),
        transforms.ToTensor(),
        transforms.Normalize(mean, std),
    ])
    print(f"Loaded MobileNetV3-Small ({num_classes} classes)", file=sys.stderr)

    model.to(device).eval()
    classes = checkpoint["classes"]
    return model, tf, classes


@torch.no_grad()
def classify_frame(bgr_frame, model, tf, device):
    """Return (class_index, confidence, probs_tensor) for one BGR frame."""
    rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
    pil = Image.fromarray(rgb)
    tensor = tf(pil).unsqueeze(0).to(device)
    logits = model(tensor)
    probs = F.softmax(logits, dim=1)[0]
    idx = probs.argmax().item()
    return idx, probs[idx].item(), probs


def draw_overlay(frame, label: str, confidence: float, output_val: int, classes, probs):
    """Draw classification results on the frame."""
    h, w = frame.shape[:2]
    colour = (0, 220, 0) if output_val == 1 else (0, 60, 220)

    # Main label banner
    cv2.rectangle(frame, (0, 0), (w, 50), (0, 0, 0), -1)
    text = f"{'[1] ' if output_val == 1 else '[0] '}{label}  {confidence * 100:.1f}%"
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
        cv2.putText(frame, f"{cls} {p * 100:.0f}%",
                    (bar_x + bar_max_w + 5, bar_y + i * (bar_h + 4) + bar_h - 3),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, (220, 220, 220), 1, cv2.LINE_AA)

    return frame


def build_udp_writer(host: str, port: int, width: int, height: int, fps: int):
    """
    Create a cv2.VideoWriter that encodes frames to H.264 and sends them
    over UDP via GStreamer RTP pipeline.
    """
    gst_pipeline = (
        f"appsrc ! videoconvert ! video/x-raw,format=I420 ! "
        f"x264enc bitrate=2000 speed-preset=ultrafast tune=zerolatency ! "
        f"h264parse ! rtph264pay config-interval=1 pt=96 ! "
        f"udpsink host={host} port={port}"
    )
    writer = cv2.VideoWriter(
        gst_pipeline,
        cv2.CAP_GSTREAMER,
        0,  # fourcc not used with GStreamer
        fps,
        (width, height),
        True,  # isColor
    )
    if not writer.isOpened():
        print(
            f"WARNING: Could not open GStreamer UDP writer pipeline. "
            f"Make sure OpenCV is built with GStreamer support.\n"
            f"Pipeline: {gst_pipeline}",
            file=sys.stderr,
        )
        return None
    print(f"UDP streaming to {host}:{port} ({width}x{height}@{fps}fps)", file=sys.stderr)
    return writer


def build_capture_source(source_str: str):
    """
    Build a cv2.VideoCapture from the source string.
    Supports: integer camera index, file path, or GStreamer pipeline.
    """
    # Try parsing as integer camera index
    try:
        source = int(source_str)
        cap = cv2.VideoCapture(source)
        if not cap.isOpened():
            sys.exit(f"ERROR: could not open camera index: {source}")
        return cap
    except ValueError:
        pass

    # Check if it's a GStreamer pipeline (contains '!')
    if "!" in source_str:
        # Ensure it ends with appsink for OpenCV
        pipeline = source_str.strip()
        if "appsink" not in pipeline:
            pipeline += " ! appsink"
        cap = cv2.VideoCapture(pipeline, cv2.CAP_GSTREAMER)
        if not cap.isOpened():
            sys.exit(
                f"ERROR: could not open GStreamer pipeline: {pipeline}\n"
                f"Make sure OpenCV is built with GStreamer support."
            )
        return cap

    # Otherwise treat as file path
    if not Path(source_str).exists():
        sys.exit(f"ERROR: video file not found: {source_str}")
    cap = cv2.VideoCapture(source_str)
    if not cap.isOpened():
        sys.exit(f"ERROR: could not open video file: {source_str}")
    return cap


def main():
    parser = argparse.ArgumentParser(
        description="Classify video stream frames → 1 (correct_plate) or 0 (other)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Local camera, print classifications
  python stream_classify.py --source 0

  # GStreamer libcamera source (Raspberry Pi)
  python stream_classify.py --source "libcamerasrc ! video/x-raw,width=1280,height=720,framerate=30/1 ! videoconvert ! appsink"

  # Classify + stream annotated video to remote host
  python stream_classify.py --source 0 --udp-host 192.168.0.103 --send-overlay

  # Headless classify from video file
  python stream_classify.py --source video.mp4 --no_preview > results.txt
""",
    )
    parser.add_argument(
        "--source", default="0",
        help="Camera index (0, 1, …), path to video file, or GStreamer pipeline string"
    )
    parser.add_argument(
        "--model", default="mobilenet_plate.pt",
        help="Path to the trained .pt checkpoint"
    )
    parser.add_argument(
        "--threshold", type=float, default=0.5,
        help="Minimum confidence for correct_plate to output 1 (default: 0.5)"
    )
    parser.add_argument(
        "--no_preview", action="store_true",
        help="Disable the live preview window"
    )
    parser.add_argument(
        "--skip", type=int, default=1,
        help="Process every Nth frame (default: 1 = every frame)"
    )
    # UDP streaming options
    parser.add_argument(
        "--udp-host", default=None,
        help="Destination host/IP for UDP video stream (enables streaming)"
    )
    parser.add_argument(
        "--udp-port", type=int, default=5000,
        help="Destination UDP port for video stream (default: 5000)"
    )
    parser.add_argument(
        "--send-overlay", action="store_true",
        help="Send frames with classification overlay drawn (default: send raw frames)"
    )
    parser.add_argument(
        "--stream-fps", type=int, default=0,
        help="FPS for the UDP stream (default: auto-detect from source)"
    )

    args = parser.parse_args()

    # Validate model
    model_path = Path(args.model)
    if not model_path.exists():
        sys.exit(f"ERROR: model not found: {model_path}")

    # Select device
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device: {device}", file=sys.stderr)

    # Load model
    model, tf, classes = load_model(model_path, device)

    if "correct_plate" not in classes:
        sys.exit(f"ERROR: 'correct_plate' not in model classes: {classes}")
    correct_plate_idx = classes.index("correct_plate")

    # Open video source
    cap = build_capture_source(args.source)

    # Determine frame dimensions and fps
    frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    frame_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    source_fps = int(cap.get(cv2.CAP_PROP_FPS))
    if source_fps <= 0:
        source_fps = 30  # fallback

    stream_fps = args.stream_fps if args.stream_fps > 0 else source_fps

    print(f"Source: {args.source}", file=sys.stderr)
    print(f"Resolution: {frame_width}x{frame_height} @ {source_fps}fps", file=sys.stderr)
    print(f"Classes: {classes}", file=sys.stderr)
    print(f"Threshold for output=1: {args.threshold}", file=sys.stderr)
    print(f"Skip: every {args.skip} frame(s)", file=sys.stderr)

    # Check preview support
    if not args.no_preview:
        ret, test_frame = cap.read()
        if ret and test_frame is not None:
            try:
                cv2.imshow("test", test_frame)
                cv2.waitKey(1)
                cv2.destroyAllWindows()
            except cv2.error:
                print(
                    "WARNING: OpenCV has no GUI support (headless build). "
                    "Preview disabled. Install opencv-python (not headless) "
                    "to enable it.",
                    file=sys.stderr,
                )
                args.no_preview = True
        # Reset capture position if possible
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    # Setup UDP writer if requested
    udp_writer = None
    if args.udp_host:
        udp_writer = build_udp_writer(
            args.udp_host, args.udp_port,
            frame_width, frame_height, stream_fps
        )

    if not args.no_preview:
        print("Press Q in preview window to quit.", file=sys.stderr)
    print("", file=sys.stderr)

    frame_num = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            frame_num += 1
            if frame_num % args.skip != 0:
                # Even if we skip classification, still send raw frame if streaming
                if udp_writer and not args.send_overlay:
                    udp_writer.write(frame)
                continue

            # Classify
            idx, confidence, probs = classify_frame(frame, model, tf, device)
            label = classes[idx]

            # Output 1 only when correct_plate AND confidence >= threshold
            output_val = 1 if (idx == correct_plate_idx and confidence >= args.threshold) else 0

            # Print classification result to stdout
            print(output_val, flush=True)

            # Draw overlay on a copy if needed
            if (not args.no_preview) or (udp_writer and args.send_overlay):
                overlay_frame = frame.copy()
                draw_overlay(overlay_frame, label, confidence, output_val, classes, probs)
            else:
                overlay_frame = None

            # Send frame over UDP
            if udp_writer:
                if args.send_overlay and overlay_frame is not None:
                    udp_writer.write(overlay_frame)
                else:
                    udp_writer.write(frame)

            # Show preview
            if not args.no_preview:
                try:
                    cv2.imshow("Plate classifier (Q to quit)", overlay_frame)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
                except cv2.error:
                    args.no_preview = True

    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        if udp_writer:
            udp_writer.release()
        try:
            cv2.destroyAllWindows()
        except cv2.error:
            pass
        print("\nStopped.", file=sys.stderr)


if __name__ == "__main__":
    main()
