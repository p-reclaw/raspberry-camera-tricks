#!/bin/sh
set -eu

PORT=5000
RESOLUTION=""
HORIZONTAL_FLIP=0
VERTICAL_FLIP=0
INSTALL_REQ=0
SINK=""
VIDEO_SINK="autovideosink"
LATENCY=30

usage() {
  cat <<EOF
Usage: $0 [options]

Options:
  --install-req         Install required packages with apt
  --port PORT           UDP port to listen on (default: 5000)
  --resolution VALUE    Output resolution, e.g. 720p, 1080p, 1280x720
                        If omitted, no scaling is applied
  --horizontal-flip     Apply horizontal flip
  --vertical-flip       Apply vertical flip
  --sink PATH           Write output video to file instead of displaying in a window
  --video-sink NAME     Video sink for display mode (default: autovideosink)
  --latency MS          RTP jitterbuffer latency in ms (default: 30)
  --help                Show this help
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
  --install-req)
    INSTALL_REQ=1
    shift
    ;;
  --horizontal-flip)
    HORIZONTAL_FLIP=1
    shift
    ;;
  --vertical-flip)
    VERTICAL_FLIP=1
    shift
    ;;
  --port)
    [ "$#" -ge 2 ] || { echo "Error: --port requires a value" >&2; exit 1; }
    PORT=$2
    shift 2
    ;;
  --resolution)
    [ "$#" -ge 2 ] || { echo "Error: --resolution requires a value" >&2; exit 1; }
    RESOLUTION=$2
    shift 2
    ;;
  --sink)
    [ "$#" -ge 2 ] || { echo "Error: --sink requires a value" >&2; exit 1; }
    SINK=$2
    shift 2
    ;;
  --video-sink)
    [ "$#" -ge 2 ] || { echo "Error: --video-sink requires a value" >&2; exit 1; }
    VIDEO_SINK=$2
    shift 2
    ;;
  --latency)
    [ "$#" -ge 2 ] || { echo "Error: --latency requires a value" >&2; exit 1; }
    LATENCY=$2
    shift 2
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
    gstreamer1.0-libav \
    gstreamer1.0-gl \
    gstreamer1.0-plugins-ugly
fi

VIDEO_SCALE=""
if [ -n "$RESOLUTION" ]; then
  case "$RESOLUTION" in
  720p)
    VIDEO_SCALE="video/x-raw,width=1280,height=720"
    ;;
  1080p)
    VIDEO_SCALE="video/x-raw,width=1920,height=1080"
    ;;
  480p)
    VIDEO_SCALE="video/x-raw,width=854,height=480"
    ;;
  *x*)
    WIDTH=$(printf '%s' "$RESOLUTION" | cut -d'x' -f1)
    HEIGHT=$(printf '%s' "$RESOLUTION" | cut -d'x' -f2)
    case "$WIDTH" in ''|*[!0-9]*) echo "Error: invalid resolution width: $RESOLUTION" >&2; exit 1 ;; esac
    case "$HEIGHT" in ''|*[!0-9]*) echo "Error: invalid resolution height: $RESOLUTION" >&2; exit 1 ;; esac
    VIDEO_SCALE="video/x-raw,width=$WIDTH,height=$HEIGHT"
    ;;
  *)
    echo "Error: unsupported resolution: $RESOLUTION" >&2
    echo "Supported values: 480p, 720p, 1080p, or WIDTHxHEIGHT" >&2
    exit 1
    ;;
  esac
fi

PIPELINE="udpsrc port=$PORT caps=application/x-rtp,media=video,encoding-name=H264,payload=96,clock-rate=90000 \
! rtpjitterbuffer latency=$LATENCY drop-on-latency=true \
! rtph264depay \
! h264parse \
! avdec_h264"

if [ "$VERTICAL_FLIP" -eq 1 ] || [ "$HORIZONTAL_FLIP" -eq 1 ] || [ -n "$VIDEO_SCALE" ] || [ -n "$SINK" ]; then
  PIPELINE="$PIPELINE ! videoconvert"
fi

if [ "$VERTICAL_FLIP" -eq 1 ]; then
  PIPELINE="$PIPELINE ! videoflip method=vertical-flip"
fi

if [ "$HORIZONTAL_FLIP" -eq 1 ]; then
  PIPELINE="$PIPELINE ! videoflip method=horizontal-flip"
fi

if [ -n "$VIDEO_SCALE" ]; then
  PIPELINE="$PIPELINE ! videoscale ! $VIDEO_SCALE"
fi

if [ -n "$SINK" ]; then
  case "$SINK" in
  *.mp4)
    PIPELINE="$PIPELINE ! x264enc tune=zerolatency speed-preset=ultrafast key-int-max=30 bframes=0 byte-stream=true ! mp4mux streamable=true fragment-duration=1000 ! filesink location=$SINK"
    ;;
  *.mkv)
    PIPELINE="$PIPELINE ! x264enc tune=zerolatency speed-preset=ultrafast key-int-max=30 bframes=0 byte-stream=true ! matroskamux ! filesink location=$SINK"
    ;;
  *.avi)
    PIPELINE="$PIPELINE ! x264enc tune=zerolatency speed-preset=ultrafast key-int-max=30 bframes=0 byte-stream=true ! avimux ! filesink location=$SINK"
    ;;
  *)
    echo "Error: unsupported sink file extension: $SINK" >&2
    echo "Supported output extensions: .mp4, .mkv, .avi" >&2
    exit 1
    ;;
  esac
else
  case "$VIDEO_SINK" in
  glimagesink|xvimagesink|ximagesink|kmssink|waylandsink)
    PIPELINE="$PIPELINE ! $VIDEO_SINK sync=false async=false"
    ;;
  *)
    PIPELINE="$PIPELINE ! $VIDEO_SINK sync=false"
    ;;
  esac
fi

echo "Running pipeline:"
echo "gst-launch-1.0 -v $PIPELINE"

exec sh -c "gst-launch-1.0 -v $PIPELINE"
