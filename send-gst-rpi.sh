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
  --no-inline           Disable inline SPS/PPS
  --help                Show this help

Examples:
  $0 --host 192.168.1.10
  $0 --host 192.168.1.10 --port 6000
  $0 --host 192.168.1.10 --resolution 1080p --framerate 60
  $0 --host 192.168.1.10 --width 1920 --height 1080 --bitrate 4000000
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
    gstreamer1.0-libav \
    gstreamer1.0-gl \
    gstreamer1.0-plugins-ugly
  exit 0
fi

[ -n "$HOST" ] || { echo "Error: --host is required" >&2; usage >&2; exit 1; }

case "$PORT" in ''|*[!0-9]*) echo "Error: invalid port: $PORT" >&2; exit 1 ;; esac
case "$WIDTH" in ''|*[!0-9]*) echo "Error: invalid width: $WIDTH" >&2; exit 1 ;; esac
case "$HEIGHT" in ''|*[!0-9]*) echo "Error: invalid height: $HEIGHT" >&2; exit 1 ;; esac
case "$FRAMERATE" in ''|*[!0-9]*) echo "Error: invalid framerate: $FRAMERATE" >&2; exit 1 ;; esac
case "$BITRATE" in ''|*[!0-9]*) echo "Error: invalid bitrate: $BITRATE" >&2; exit 1 ;; esac


RPICAM_CMD="rpicam-vid -t 0 --width $WIDTH --height $HEIGHT --framerate $FRAMERATE --bitrate $BITRATE"

if [ "$INLINE" -eq 1 ]; then
  RPICAM_CMD="$RPICAM_CMD --inline"
fi

RPICAM_CMD="$RPICAM_CMD -o -"

GST_CMD="gst-launch-1.0 -v \
fdsrc ! h264parse ! rtph264pay config-interval=1 pt=96 ! udpsink host=$HOST port=$PORT"

echo "Running sender:"
echo "$RPICAM_CMD | $GST_CMD"

exec sh -c "$RPICAM_CMD | $GST_CMD"
