#!/bin/sh
set -eu

HOST=""
PORT=5000
RTSP_URL=""
FRAMERATE=0
BITRATE=0
INLINE=1
INSTALL_REQ=0
TRANSCODE=0
WIDTH=0
HEIGHT=0
RTSP_LATENCY=200
RTSP_PROTOCOLS="tcp"

usage() {
  cat <<EOF
Usage: $0 --host HOST --source RTSP_URL [options]

Reads an RTSP video stream and re-streams it as RTP/H.264 over UDP.

Options:
--install-req           Install required packages with apt
--host HOST             Destination host or IP address (required)
--port PORT             Destination UDP port (default: 5000)
--source URL            RTSP source URL (required)
--rtsp-latency MS       RTSP source latency in ms (default: 200)
--rtsp-protocols PROTO  RTSP transport protocol: tcp, udp, udp-mcast (default: tcp)
--transcode             Force transcoding (decode + re-encode)
--resolution VALUE      Output resolution (only with --transcode): 720p, 1080p, 480p, or WIDTHxHEIGHT
--width WIDTH           Output width (only with --transcode, overrides --resolution width)
--height HEIGHT         Output height (only with --transcode, overrides --resolution height)
--framerate FPS         Output framerate (only with --transcode, 0 = passthrough)
--bitrate BPS           H.264 bitrate in bits/sec (only with --transcode, 0 = encoder default)
--no-inline             Disable inline SPS/PPS (set config-interval=0)
--help                  Show this help

Modes:
Passthrough (default):
  Receives H.264 from RTSP source and re-packetizes into RTP without
  decoding or re-encoding. Lowest latency and CPU usage.

Transcode (--transcode):
  Decodes the incoming stream and re-encodes with x264enc.
  Allows resolution/framerate/bitrate changes.

Examples:
# Passthrough - just relay the H.264 stream
$0 --host 192.168.1.10 --source rtsp://camera.local:554/stream

# Passthrough with custom port and latency
$0 --host 192.168.1.10 --port 6000 --source rtsp://192.168.1.100:554/live --rtsp-latency 500

# Transcode to 720p at 2Mbps
$0 --host 192.168.1.10 --source rtsp://camera.local:554/stream --transcode --resolution 720p --bitrate 2000000

# Transcode with custom resolution and framerate
$0 --host 192.168.1.10 --source rtsp://camera.local:554/stream --transcode --width 640 --height 480 --framerate 15 --bitrate 1000000

# Install dependencies
$0 --install-req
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
  --source)
    [ "$#" -ge 2 ] || { echo "Error: --source requires a value" >&2; exit 1; }
    RTSP_URL=$2
    shift 2
    ;;
  --rtsp-latency)
    [ "$#" -ge 2 ] || { echo "Error: --rtsp-latency requires a value" >&2; exit 1; }
    RTSP_LATENCY=$2
    shift 2
    ;;
  --rtsp-protocols)
    [ "$#" -ge 2 ] || { echo "Error: --rtsp-protocols requires a value" >&2; exit 1; }
    RTSP_PROTOCOLS=$2
    shift 2
    ;;
  --transcode)
    TRANSCODE=1
    shift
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
    echo "Error: unknown argument: $1" >&2
    usage >&2
    exit 1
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
    gstreamer1.0-gl
  echo "Dependencies installed successfully."
  exit 0
fi

[ -n "$HOST" ] || { echo "Error: --host is required" >&2; usage >&2; exit 1; }
[ -n "$RTSP_URL" ] || { echo "Error: --source is required" >&2; usage >&2; exit 1; }

case "$PORT" in ''|*[!0-9]*) echo "Error: invalid port: $PORT" >&2; exit 1 ;; esac
case "$RTSP_LATENCY" in ''|*[!0-9]*) echo "Error: invalid rtsp-latency: $RTSP_LATENCY" >&2; exit 1 ;; esac

if [ "$TRANSCODE" -eq 1 ]; then
  case "$WIDTH" in ''|*[!0-9]*) echo "Error: invalid width: $WIDTH" >&2; exit 1 ;; esac
  case "$HEIGHT" in ''|*[!0-9]*) echo "Error: invalid height: $HEIGHT" >&2; exit 1 ;; esac
  case "$FRAMERATE" in ''|*[!0-9]*) echo "Error: invalid framerate: $FRAMERATE" >&2; exit 1 ;; esac
  case "$BITRATE" in ''|*[!0-9]*) echo "Error: invalid bitrate: $BITRATE" >&2; exit 1 ;; esac
fi

# Determine config-interval for rtph264pay
if [ "$INLINE" -eq 1 ]; then
  CONFIG_INTERVAL=1
else
  CONFIG_INTERVAL=0
fi

if [ "$TRANSCODE" -eq 0 ]; then
  # Passthrough mode: depay, parse, re-pay, send
  GST_CMD="gst-launch-1.0 -v \
  rtspsrc location=\"$RTSP_URL\" latency=$RTSP_LATENCY protocols=$RTSP_PROTOCOLS \
  ! rtph264depay \
  ! h264parse \
  ! rtph264pay config-interval=$CONFIG_INTERVAL pt=96 \
  ! udpsink host=$HOST port=$PORT"
else
  # Transcode mode: depay, decode, optionally scale/rate, encode, pay, send

  # Build videoscale + capsfilter if resolution is specified
  SCALE_CAPS=""
  if [ "$WIDTH" -gt 0 ] && [ "$HEIGHT" -gt 0 ]; then
    SCALE_CAPS="! videoscale ! video/x-raw,width=$WIDTH,height=$HEIGHT"
  fi

  # Build videorate + capsfilter if framerate is specified
  RATE_CAPS=""
  if [ "$FRAMERATE" -gt 0 ]; then
    RATE_CAPS="! videorate ! video/x-raw,framerate=$FRAMERATE/1"
  fi

  # Build encoder options
  ENCODER_OPTS="speed-preset=ultrafast tune=zerolatency"
  if [ "$BITRATE" -gt 0 ]; then
    # x264enc bitrate is in kbps
    BITRATE_KBPS=$((BITRATE / 1000))
    ENCODER_OPTS="$ENCODER_OPTS bitrate=$BITRATE_KBPS"
  fi

  GST_CMD="gst-launch-1.0 -v \
  rtspsrc location=\"$RTSP_URL\" latency=$RTSP_LATENCY protocols=$RTSP_PROTOCOLS \
  ! rtph264depay \
  ! h264parse \
  ! avdec_h264 \
  ! videoconvert \
  $SCALE_CAPS \
  $RATE_CAPS \
  ! x264enc $ENCODER_OPTS \
  ! h264parse \
  ! rtph264pay config-interval=$CONFIG_INTERVAL pt=96 \
  ! udpsink host=$HOST port=$PORT"
fi

echo "Running RTSP relay:"
echo "$GST_CMD"
echo ""

exec sh -c "$GST_CMD"