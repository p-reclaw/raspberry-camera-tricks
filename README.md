# Raspberry Pi Camera Utility Scripts - GStreamer Video Streaming Scripts

Stream H.264 video from a Raspberry Pi camera over UDP using GStreamer.

## Scripts

| Script | Role | Description |
|--------|------|-------------|
| `send-gst.sh` | Sender | Pure GStreamer pipeline using `libcamerasrc` |
| `send-gst-rpi.sh` | Sender | Uses `rpicam-vid` piped into GStreamer |
| `receive-gst.sh` | Receiver | Receives and displays the UDP stream |

## Setup

### Sender (Raspberry Pi)

Install required GStreamer packages:

```sh
# For send-gst.sh (libcamerasrc)
./send-gst.sh --install-req

# For send-gst-rpi.sh (rpicam-vid), same packages minus gstreamer1.0-libcamera
./send-gst-rpi.sh --install-req
```

### Receiver (Linux/macOS/Windows)

Install GStreamer on the receiving machine:

```sh
# Debian/Ubuntu
./receive-gst.sh --install-req

# macOS (Homebrew)
brew install gstreamer

# Windows — download from https://gstreamer.freedesktop.org/download/
```

## Usage

### Sending — `send-gst.sh` (libcamerasrc, no rpicam-vid)

```sh
# Basic — stream 720p@30fps to a host
./send-gst.sh --host 192.168.0.103

# 1080p at 60fps with higher bitrate
./send-gst.sh --host 192.168.0.103 --resolution 1080p --framerate 60 --bitrate 8000000

# Custom resolution
./send-gst.sh --host 192.168.0.103 --width 1920 --height 1080

# Force software encoder (if hardware encoder fails)
./send-gst.sh --host 192.168.0.103 --encoder sw

# Force hardware encoder
./send-gst.sh --host 192.168.0.103 --encoder hw

# Different port
./send-gst.sh --host 192.168.0.103 --port 6000

# 480p low-bitrate stream
./send-gst.sh --host 192.168.0.103 --resolution 480p --bitrate 500000
```

### Sending — `send-gst-rpi.sh` (rpicam-vid)

```sh
# Basic — stream 720p@30fps to a host
./send-gst-rpi.sh --host 192.168.0.103

# 1080p at 60fps with higher bitrate
./send-gst-rpi.sh --host 192.168.0.103 --resolution 1080p --framerate 60 --bitrate 8000000

# Custom resolution and port
./send-gst-rpi.sh --host 192.168.0.103 --width 1280 --height 960 --port 6000

# Disable inline SPS/PPS headers
./send-gst-rpi.sh --host 192.168.0.103 --no-inline
```

### Receiving — `receive-gst.sh`

```sh
# Basic — listen on default port 5000 and display video
./receive-gst.sh

# Listen on a different port
./receive-gst.sh --port 6000

# Save to file instead of displaying
./receive-gst.sh --output file --filename recording.mp4

# Save to file AND display simultaneously
./receive-gst.sh --output both --filename recording.mp4

# Headless — save only, no window (e.g. on a server)
./receive-gst.sh --output file --filename capture.mp4
```

## End-to-End Examples

### Example 1: Basic 720p stream

```sh
# On the Pi (sender):
./send-gst.sh --host 192.168.0.103

# On the receiver (192.168.0.103):
./receive-gst.sh
```

### Example 2: High-quality 1080p60 stream

```sh
# On the Pi (sender):
./send-gst.sh --host 192.168.0.103 --resolution 1080p --framerate 60 --bitrate 10000000

# On the receiver:
./receive-gst.sh
```

### Example 3: Low-latency stream on custom port

```sh
# On the Pi (sender) — using rpicam-vid:
./send-gst-rpi.sh --host 192.168.0.103 --port 6000 --bitrate 4000000

# On the receiver:
./receive-gst.sh --port 6000
```

### Example 4: Record stream to file on receiver

```sh
# On the Pi (sender):
./send-gst.sh --host 192.168.0.103

# On the receiver:
./receive-gst.sh --output file --filename ~/Videos/capture.mp4
```

### Example 5: Fallback to software encoder

If the hardware encoder fails with "not enough memory" errors:

```sh
# On the Pi:
./send-gst.sh --host 192.168.0.103 --encoder sw --bitrate 4000000
```

## Options Reference

### send-gst.sh / send-gst-rpi.sh

| Option | Default | Description |
|--------|---------|-------------|
| `--host HOST` | *(required)* | Destination IP address |
| `--port PORT` | `5000` | Destination UDP port |
| `--resolution VALUE` | `720p` | `480p`, `720p`, `1080p`, or `WIDTHxHEIGHT` |
| `--width WIDTH` | `1280` | Override width (pixels) |
| `--height HEIGHT` | `720` | Override height (pixels) |
| `--framerate FPS` | `30` | Capture framerate |
| `--bitrate BPS` | `2000000` | H.264 bitrate (bits/sec) |
| `--encoder TYPE` | `auto` | `auto`, `hw`, or `sw` *(send-gst.sh only)* |
| `--no-inline` | *(off)* | Disable inline SPS/PPS headers |
| `--install-req` | | Install required apt packages |

### receive-gst.sh

| Option | Default | Description |
|--------|---------|-------------|
| `--port PORT` | `5000` | UDP port to listen on |
| `--output TYPE` | `display` | `display`, `file`, or `both` |
| `--filename FILE` | `output.mp4` | Output file path (for `file`/`both` modes) |
| `--install-req` | | Install required apt packages |

## Troubleshooting

### "no element libcamerasrc"

```sh
sudo apt install gstreamer1.0-libcamera
```

Or use `send-gst-rpi.sh` which does not require this plugin.

### "Failed to process frame" / "not enough memory" (v4l2h264enc)

The hardware encoder is failing. Options:

1. Use `--encoder sw` to force software encoding
2. Increase GPU memory in `/boot/firmware/config.txt`:
   ```
   gpu_mem=256
   ```
   Then reboot.

### No video on receiver

- Ensure sender and receiver use the same port
- Check firewall: `sudo ufw allow 5000/udp`
- Verify network connectivity: `ping <receiver-ip>` from the Pi

### High latency

- The `sw` encoder uses `tune=zerolatency` by default
- On the receiver, ensure the pipeline uses low-latency settings (the script handles this)
- Reduce resolution or bitrate if the Pi CPU is overloaded

## Network Diagram

```
┌─────────────────────┐          UDP/:5000          ┌─────────────────────┐
│   Raspberry Pi      │ ──────────────────────────▶ │   Receiver PC       │
│                     │                             │                     │
│  send-gst.sh        │    H.264 RTP over UDP       │  receive-gst.sh     │
│  send-gst-rpi.sh    │                             │                     │
└─────────────────────┘                             └─────────────────────┘
```

## Author
Paweł Recław