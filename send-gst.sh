#!/bin/sh
set -eu

HOST=""
PORT=5000
WIDTH=1280
HEIGHT=720
FRAMERATE=30
BITRATE=2000000
INLINE=1
INSTALL_REQ=0
ENCODER="auto"

usage() {
  cat <<EOF
Usage: $0 --host HOST [options]

Options:
--install-req         Install required packages with apt
--host HOST           Destination host or IP address (required)
--port PORT           Destination UDP port (default: 5000)
--resolution VALUE    Capture resolution: 720p, 1080p, 480p, or WIDTHxHEIGHT (default: 720p)
--width WIDTH         Capture width in pixels (overrides --resolution width)
--height HEIGHT       Capture height in pixels (overrides --resolution height)
--framerate FPS       Capture framerate (default: 30)
--bitrate BPS         H.264 bitrate in bits/sec (default: 2000000)
--encoder ENCODER     Encoder: auto, hw, sw (default: auto)
--no-inline           Disable inline SPS/PPS (config-interval=0)
--help                Show this help

Encoders:
auto    Try hardware (v4l2h264enc) first, fall back to software (x264enc)
hw      Force hardware encoder (v4l2h264enc)
sw      Force software encoder (x264enc)

Examples:
$0 --host 192.168.1.10
$0 --host 192.168.1.10 --port 6000
$0 --host 192.168.1.10 --resolution 1080p --framerate 60
$0 --host 192.168.1.10 --width 1920 --height 1080 --bitrate 4000000
$0 --host 192.168.1.10 --encoder sw
EOF
}

parse_resolution() {
  case "$1" in
  720p)
    WIDTH=1280
    HEIGHT=720
    ;;
  1080p)
    WIDTH=1920
    HEIGHT=1080
    ;;
  480p)
    WIDTH=854
    HEIGHT=480
    ;;
  *x*)
    RES_W=$(printf '%s' "$1" | cut -d'x' -f1)
    RES_H=$(printf '%s' "$1" | cut -d'x' -f2)
    case "$RES_W" in ''|*[!0-9]*) echo "Error: invalid resolution width: $1" >&2; exit 1 ;; esac
    case "$RES_H" in ''|*[!0-9]*) echo "Error: invalid resolution height: $1" >&2; exit 1 ;; esac
    WIDTH=$RES_W
    HEIGHT=$RES_H
    ;;
  *)
    echo "Error: unsupported resolution: $1" >&2
    echo "Supported values: 480p, 720p, 1080p, or WIDTHxHEIGHT" >&2
    exit 1
    ;;
  esac
}

while [ "$#" -gt 0 ]; do
  case "$1" in
  --install-req)
    INSTALL_REQ=1
    shift
    ;;
  --host)
    [ "$#" -ge 2 ] || { echo "Error: --host requires a value" >&2; exit 1; }
    HOST=$2
    shift 2
    ;;
  --port)
    [ "$#" -ge 2 ] || { echo "Error: --port requires a value" >&2; exit 1; }
    PORT=$2
    shift 2
    ;;
  --resolution)
    [ "$#" -ge 2 ] || { echo "Error: --resolution requires a value" >&2; exit 1; }
    parse_resolution "$2"
    shift 2
    ;;
  --width)
    [ "$#" -ge 2 ] || { echo "Error: --width requires a value" >&2; exit 1; }
    WIDTH=$2
    shift 2
    ;;
  --height)
    [ "$#" -ge 2 ] || { echo "Error: --height requires a value" >&2; exit 1; }
    HEIGHT=$2
    shift 2
    ;;
  --framerate)
    [ "$#" -ge 2 ] || { echo "Error: --framerate requires a value" >&2; exit 1; }
    FRAMERATE=$2
    shift 2
    ;;
  --bitrate)
    [ "$#" -ge 2 ] || { echo "Error: --bitrate requires a value" >&2; exit 1; }
    BITRATE=$2
    shift 2
    ;;
  --encoder)
    [ "$#" -ge 2 ] || { echo "Error: --encoder requires a value" >&2; exit 1; }
    ENCODER=$2
    shift 2
    ;;
  --no-inline)
    INLINE=0
    shift
    ;;
  --help|-h)
    usage
    exit 0
    ;;
  *)
    if [ -z "$HOST" ]; then
      HOST=$1
      shift
    else
      echo "Error: unknown argument: $1" >&2
      usage >&2
      exit 1
    fi
    ;;
  esac
done

if [ "$INSTALL_REQ" -eq 1 ]; then
  sudo apt update
  sudo apt install -y \
    gstreamer1.0-tools \
    gstreamer1.0-plugins-base \
    gstreamer1.0-plugins-good \
    gstreamer1.0-plugins-bad \
    gstreamer1.0-plugins-ugly \
    gstreamer1.0-libav \
    gstreamer1.0-libcamera \
    gstreamer1.0-gl
  exit 0
fi

[ -n "$HOST" ] || { echo "Error: --host is required" >&2; usage >&2; exit 1; }

case "$PORT" in ''|*[!0-9]*) echo "Error: invalid port: $PORT" >&2; exit 1 ;; esac
case "$WIDTH" in ''|*[!0-9]*) echo "Error: invalid width: $WIDTH" >&2; exit 1 ;; esac
case "$HEIGHT" in ''|*[!0-9]*) echo "Error: invalid height: $HEIGHT" >&2; exit 1 ;; esac
case "$FRAMERATE" in ''|*[!0-9]*) echo "Error: invalid framerate: $FRAMERATE" >&2; exit 1 ;; esac
case "$BITRATE" in ''|*[!0-9]*) echo "Error: invalid bitrate: $BITRATE" >&2; exit 1 ;; esac

# Check for libcamerasrc
if ! gst-inspect-1.0 libcamerasrc >/dev/null 2>&1; then
  echo "Error: libcamerasrc GStreamer plugin not found." >&2
  echo "Install it with: $0 --install-req" >&2
  exit 1
fi

# Determine config-interval for rtph264pay
if [ "$INLINE" -eq 1 ]; then
  CONFIG_INTERVAL=1
else
  CONFIG_INTERVAL=0
fi

# Bitrate in kbps for x264enc
BITRATE_KBPS=$((BITRATE / 1000))

# Determine encoder to use
select_encoder() {
  case "$ENCODER" in
  hw)
    echo "hw"
    ;;
  sw)
    echo "sw"
    ;;
  auto)
    if gst-inspect-1.0 v4l2h264enc >/dev/null 2>&1; then
      echo "hw"
    else
      echo "sw"
    fi
    ;;
  *)
    echo "Error: invalid encoder: $ENCODER (use: auto, hw, sw)" >&2
    exit 1
    ;;
  esac
}

SELECTED_ENCODER=$(select_encoder)

# Build the GStreamer pipeline
build_pipeline() {
  SRC="libcamerasrc"
  SRC_CAPS="video/x-raw,format=(string)NV12,width=${WIDTH},height=${HEIGHT},framerate=${FRAMERATE}/1"

  case "$SELECTED_ENCODER" in
  hw)
    ENC_PIPELINE="v4l2h264enc extra-controls=controls,repeat_sequence_header=1,video_bitrate=${BITRATE} ! video/x-h264,level=(string)4"
    ;;
  sw)
    ENC_PIPELINE="videoconvert ! x264enc bitrate=${BITRATE_KBPS} speed-preset=ultrafast tune=zerolatency"
    ;;
  esac

  RTP_SINK="h264parse ! rtph264pay config-interval=${CONFIG_INTERVAL} pt=96 ! udpsink host=${HOST} port=${PORT}"

  echo "${SRC} ! ${SRC_CAPS} ! ${ENC_PIPELINE} ! ${RTP_SINK}"
}

PIPELINE=$(build_pipeline)

echo "Encoder: ${SELECTED_ENCODER}"
echo "Resolution: ${WIDTH}x${HEIGHT}@${FRAMERATE}fps"
echo "Bitrate: ${BITRATE} bps"
echo "Target: udp://${HOST}:${PORT}"
echo ""
echo "Pipeline:"
echo "  gst-launch-1.0 -v ${PIPELINE}"
echo ""

exec gst-launch-1.0 -v $PIPELINE
