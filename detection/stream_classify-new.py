#!/usr/bin/env python3
"""
stream_classify-new.py

Read video from:
  - rpicam-vid on Raspberry Pi
  - webcam index
  - video file

Classify each frame with a trained plate model.

Detection output:
  The detection result is continuously written to:

      /tmp/detected_plate

  The file is atomically overwritten and always contains either:

      1

  or:

      0

UDP streaming:
  If --host is provided together with --source rpicam, the raw camera stream is
  also encoded to H264/RTP and sent over UDP to the given host.

Examples:

    python stream_classify-new.py \
      --source rpicam \
      --width 640 \
      --height 480 \
      --framerate 10 \
      --no_preview

    python stream_classify-new.py \
      --source rpicam \
      --width 640 \
      --height 480 \
      --framerate 10 \
      --host 192.168.0.123 \
      --udp_port 5000 \
      --no_preview

    python stream_classify-new.py \
      --source rpicam \
      --width 640 \
      --height 480 \
      --framerate 10 \
      --host 192.168.0.123 \
      --rpicam_args "--hflip" \
      --no_preview

Dependencies:

    pip install torch torchvision pillow numpy opencv-python

On Raspberry Pi you may prefer:

    apt install -y python3-opencv

For UDP streaming:

    apt install -y \
      gstreamer1.0-tools \
      gstreamer1.0-plugins-base \
      gstreamer1.0-plugins-good \
      gstreamer1.0-plugins-bad \
      gstreamer1.0-plugins-ugly
"""

import argparse
import faulthandler
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from torchvision import models, transforms


faulthandler.enable(all_threads=True)

try:
    cv2.setNumThreads(1)
    cv2.setUseOptimized(False)
except Exception:
    pass

try:
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
except Exception:
    pass


IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]
DEFAULT_INPUT_SIZE = 224


class RpicamVidCapture:
    """
    OpenCV-like wrapper around rpicam-vid.

    It starts rpicam-vid with raw YUV420/I420 output:

        rpicam-vid -t 0 --width W --height H --framerate FPS \
            --codec yuv420 --nopreview -o -

    Each frame is read from stdout, converted to BGR, and returned like
    cv2.VideoCapture.read().
    """

    def __init__(
            self,
            width: int,
            height: int,
            framerate: int,
            rpicam_args: str = "",
    ):
        self.width = width
        self.height = height
        self.framerate = framerate
        self.frame_size = width * height * 3 // 2
        self.last_raw = None

        if shutil.which("rpicam-vid") is None:
            raise RuntimeError("rpicam-vid not found in PATH")

        cmd = [
            "rpicam-vid",
            "-t",
            "0",
            "--width",
            str(width),
            "--height",
            str(height),
            "--framerate",
            str(framerate),
            "--codec",
            "yuv420",
            "--nopreview",
        ]

        if rpicam_args.strip():
            cmd.extend(shlex.split(rpicam_args))

        cmd.extend(["-o", "-"])

        self.cmd = cmd

        print(
            "Starting rpicam-vid:",
            " ".join(shlex.quote(x) for x in cmd),
            file=sys.stderr,
        )

        self.proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            stderr=None,
            bufsize=0,
        )

    def isOpened(self):
        return (
                self.proc is not None
                and self.proc.stdout is not None
                and self.proc.poll() is None
        )

    def _read_exact(self, size: int):
        data = bytearray()

        while len(data) < size:
            if self.proc.poll() is not None:
                return None

            chunk = self.proc.stdout.read(size - len(data))

            if not chunk:
                return None

            data.extend(chunk)

        return bytes(data)

    def read(self):
        raw = self._read_exact(self.frame_size)

        if raw is None:
            return False, None

        self.last_raw = raw

        try:
            yuv = np.frombuffer(raw, dtype=np.uint8).reshape(
                (self.height * 3 // 2, self.width)
            )
            bgr = cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR_I420)
        except Exception as exc:
            print(f"ERROR: failed to decode YUV420 frame: {exc}", file=sys.stderr)
            return False, None

        return True, bgr

    def release(self):
        if self.proc is None:
            return

        if self.proc.poll() is None:
            self.proc.terminate()

            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=2)

        self.proc = None


class UdpVideoStreamer:
    """
    Sends raw I420/YUV420 frames to a GStreamer pipeline.

    Python writes raw I420 frames to GStreamer's stdin.

    Pipeline:

        fdsrc
          ! rawvideoparse
          ! videoconvert
          ! x264enc
          ! h264parse
          ! rtph264pay
          ! udpsink host=... port=...
    """

    def __init__(
            self,
            host: str,
            port: int,
            width: int,
            height: int,
            framerate: int,
            bitrate_kbps: int,
    ):
        if shutil.which("gst-launch-1.0") is None:
            raise RuntimeError(
                "gst-launch-1.0 not found. Install gstreamer1.0-tools."
            )

        self.host = host
        self.port = port
        self.width = width
        self.height = height
        self.framerate = framerate
        self.bitrate_kbps = bitrate_kbps
        self.enabled = True

        key_int_max = max(1, framerate)

        cmd = [
            "gst-launch-1.0",
            "-q",
            "fdsrc",
            "fd=0",
            "!",
            "rawvideoparse",
            f"width={width}",
            f"height={height}",
            "format=i420",
            f"framerate={framerate}/1",
            "!",
            "queue",
            "leaky=downstream",
            "max-size-buffers=2",
            "!",
            "videoconvert",
            "!",
            "x264enc",
            "tune=zerolatency",
            "speed-preset=ultrafast",
            f"bitrate={bitrate_kbps}",
            f"key-int-max={key_int_max}",
            "!",
            "h264parse",
            "config-interval=1",
            "!",
            "rtph264pay",
            "config-interval=1",
            "pt=96",
            "!",
            "udpsink",
            f"host={host}",
            f"port={port}",
            "sync=false",
            "async=false",
        ]

        print(
            "Starting UDP streamer:",
            " ".join(shlex.quote(x) for x in cmd),
            file=sys.stderr,
        )

        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=None,
            bufsize=0,
        )

    def write(self, raw_i420: bytes):
        if not self.enabled:
            return

        if self.proc is None or self.proc.stdin is None:
            self.enabled = False
            return

        if self.proc.poll() is not None:
            print("WARNING: UDP streamer process exited.", file=sys.stderr)
            self.enabled = False
            return

        try:
            self.proc.stdin.write(raw_i420)
            self.proc.stdin.flush()
        except BrokenPipeError:
            print("WARNING: UDP streamer pipe closed.", file=sys.stderr)
            self.enabled = False
        except Exception as exc:
            print(f"WARNING: UDP streamer write failed: {exc}", file=sys.stderr)
            self.enabled = False

    def release(self):
        if self.proc is None:
            return

        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except BrokenPipeError:
            pass
        except Exception:
            pass

        if self.proc.poll() is None:
            self.proc.terminate()

            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=2)

        self.proc = None


def write_detection_state(output_file: Path, value: int):
    """
    Atomically overwrite detection state file.

    The file content is always either:

        0

    or:

        1

    Atomic replace prevents the reader from seeing a partially written file.
    """
    output_file.parent.mkdir(parents=True, exist_ok=True)

    tmp_file = output_file.with_name(output_file.name + ".tmp")

    with open(tmp_file, "w", encoding="utf-8") as f:
        f.write(f"{int(value)}\n")
        print(f"{int(value)}\n")
        f.flush()
        os.fsync(f.fileno())

    os.replace(tmp_file, output_file)


def load_model(model_path: Path, device: torch.device):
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

    tf = transforms.Compose(
        [
            transforms.Resize(size + 32),
            transforms.CenterCrop(size),
            transforms.ToTensor(),
            transforms.Normalize(mean, std),
        ]
    )

    print("Loaded MobileNetV3-Small", file=sys.stderr)

    model.to(device).eval()
    classes = checkpoint["classes"]

    return model, tf, classes


@torch.no_grad()
def classify_frame(bgr_frame, model, tf, device):
    """
    Return:
        idx, confidence, probs
    """
    rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
    pil = Image.fromarray(rgb)

    tensor = tf(pil).unsqueeze(0).to(device)

    logits = model(tensor)
    probs = F.softmax(logits, dim=1)[0]

    idx = probs.argmax().item()
    confidence = probs[idx].item()

    return idx, confidence, probs


def draw_overlay(frame, label: str, confidence: float, output_val: int, classes, probs):
    h, w = frame.shape[:2]
    colour = (0, 220, 0) if output_val == 1 else (0, 60, 220)

    cv2.rectangle(frame, (0, 0), (w, 50), (0, 0, 0), -1)

    text = f"{'[1] ' if output_val == 1 else '[0] '}{label}  {confidence * 100:.1f}%"

    cv2.putText(
        frame,
        text,
        (10, 35),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.0,
        colour,
        2,
        cv2.LINE_AA,
    )

    bar_x, bar_y = 10, 60
    bar_h = 18
    bar_max_w = 220

    for i, cls in enumerate(classes):
        p = probs[i].item()
        bar_w = int(p * bar_max_w)

        c = (0, 200, 0) if cls == "correct_plate" else (180, 180, 180)

        cv2.rectangle(
            frame,
            (bar_x, bar_y + i * (bar_h + 4)),
            (bar_x + bar_w, bar_y + i * (bar_h + 4) + bar_h),
            c,
            -1,
        )

        cv2.putText(
            frame,
            f"{cls} {p * 100:.0f}%",
            (bar_x + bar_max_w + 5, bar_y + i * (bar_h + 4) + bar_h - 3),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (220, 220, 220),
            1,
            cv2.LINE_AA,
        )

    return frame


def open_source(args):
    """
    Returns an object with:
        read()
        release()
        isOpened()
    """

    if is_rpicam_source(args.source):
        return RpicamVidCapture(
            width=args.width,
            height=args.height,
            framerate=args.framerate,
            rpicam_args=args.rpicam_args,
        )

    try:
        source = int(args.source)
    except ValueError:
        source = args.source

        if not Path(source).exists():
            sys.exit(f"ERROR: video file not found: {source}")

    cap = cv2.VideoCapture(source)

    if args.width > 0:
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)

    if args.height > 0:
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)

    if args.framerate > 0:
        cap.set(cv2.CAP_PROP_FPS, args.framerate)

    return cap


def is_rpicam_source(source: str) -> bool:
    return source.lower() in ("rpicam", "rpicam-vid", "pi", "camera")


def main():
    parser = argparse.ArgumentParser(
        description="Classify video stream frames and write result to /tmp/detected_plate"
    )

    parser.add_argument(
        "--source",
        default="rpicam",
        help="rpicam, camera index, or path to a video file. Default: rpicam",
    )

    parser.add_argument(
        "--model",
        default="mobilenet_plate.pt",
        help="Path to the trained .pt checkpoint",
    )

    parser.add_argument(
        "--threshold",
        type=float,
        default=0.5,
        help="Minimum confidence for correct_plate to output 1. Default: 0.5",
    )

    parser.add_argument(
        "--no_preview",
        action="store_true",
        help="Disable the live preview window",
    )

    parser.add_argument(
        "--skip",
        type=int,
        default=1,
        help="Process every Nth frame. Default: 1",
    )

    parser.add_argument(
        "--width",
        type=int,
        default=640,
        help="Capture width. Default: 640",
    )

    parser.add_argument(
        "--height",
        type=int,
        default=480,
        help="Capture height. Default: 480",
    )

    parser.add_argument(
        "--framerate",
        type=int,
        default=10,
        help="Capture framerate. Default: 10",
    )

    parser.add_argument(
        "--rpicam_args",
        default="",
        help='Extra args passed to rpicam-vid, for example: "--hflip", "--vflip", "--rotation 180"',
    )

    parser.add_argument(
        "--host",
        default=None,
        help="If provided, send rpicam video stream as H264/RTP over UDP to this host",
    )

    parser.add_argument(
        "--udp_port",
        type=int,
        default=5000,
        help="UDP destination port. Default: 5000",
    )

    parser.add_argument(
        "--udp_bitrate",
        type=int,
        default=2000,
        help="UDP H264 bitrate in kbit/s. Default: 2000",
    )

    parser.add_argument(
        "--output_file",
        default="/tmp/detected_plate",
        help="File continuously overwritten with detection state: 1 or 0. Default: /tmp/detected_plate",
    )

    args = parser.parse_args()

    if args.skip < 1:
        sys.exit("ERROR: --skip must be >= 1")

    if args.host and not is_rpicam_source(args.source):
        sys.exit("ERROR: --host is currently supported only with --source rpicam")

    output_file = Path(args.output_file)
    write_detection_state(output_file, 0)

    model_path = Path(args.model)

    if not model_path.exists():
        sys.exit(f"ERROR: model not found: {model_path}")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Device : {device}", file=sys.stderr)

    model, tf, classes = load_model(model_path, device)

    if "correct_plate" not in classes:
        sys.exit(f"ERROR: 'correct_plate' not in model classes: {classes}")

    correct_plate_idx = classes.index("correct_plate")

    cap = open_source(args)

    if not cap.isOpened():
        sys.exit(f"ERROR: could not open source: {args.source}")

    udp_streamer = None

    if args.host:
        udp_streamer = UdpVideoStreamer(
            host=args.host,
            port=args.udp_port,
            width=args.width,
            height=args.height,
            framerate=args.framerate,
            bitrate_kbps=args.udp_bitrate,
        )

    print(f"Classes : {classes}", file=sys.stderr)
    print(f"Threshold for output=1 : {args.threshold}", file=sys.stderr)
    print(f"Detection file : {output_file}", file=sys.stderr)

    if args.host:
        print(
            f"UDP stream : H264/RTP -> {args.host}:{args.udp_port}, bitrate={args.udp_bitrate} kbit/s",
            file=sys.stderr,
        )

    print("Press Q to quit.\n", file=sys.stderr)

    frame_num = 0

    try:
        while True:
            ret, frame = cap.read()

            if not ret or frame is None:
                break

            frame_num += 1

            if udp_streamer is not None:
                raw = getattr(cap, "last_raw", None)

                if raw is not None:
                    udp_streamer.write(raw)

            if frame_num % args.skip != 0:
                continue

            idx, confidence, probs = classify_frame(frame, model, tf, device)
            label = classes[idx]

            output_val = 1 if (
                    idx == correct_plate_idx and confidence >= args.threshold
            ) else 0

            write_detection_state(output_file, output_val)

            if not args.no_preview:
                draw_overlay(frame, label, confidence, output_val, classes, probs)

                try:
                    cv2.imshow("Plate classifier  (Q to quit)", frame)

                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break

                except cv2.error:
                    print(
                        "WARNING: OpenCV has no GUI support. Preview disabled.",
                        file=sys.stderr,
                    )
                    args.no_preview = True

    except KeyboardInterrupt:
        pass

    finally:
        try:
            write_detection_state(output_file, 0)
        except Exception as exc:
            print(
                f"WARNING: failed to reset detection file to 0: {exc}",
                file=sys.stderr,
            )

        if udp_streamer is not None:
            udp_streamer.release()

        cap.release()

        try:
            cv2.destroyAllWindows()
        except cv2.error:
            pass

        print("\nStopped.", file=sys.stderr)


if __name__ == "__main__":
    main()