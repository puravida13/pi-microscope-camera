#!/bin/bash
# Installs MediaMTX on the Raspberry Pi and runs it as a service at boot.
# The microscope app pushes its stream to MediaMTX; OBS pulls it from here.
#
# Run on the Pi:  bash setup_mediamtx.sh
set -e

ARCH=$(dpkg --print-architecture)   # arm64 on 64-bit Raspberry Pi OS
if [ "$ARCH" != "arm64" ]; then
    echo "This script expects 64-bit Raspberry Pi OS (arm64), found: $ARCH"
    exit 1
fi

echo "Finding the latest MediaMTX release..."
URL=$(curl -s https://api.github.com/repos/bluenviron/mediamtx/releases/latest \
      | grep -o 'https://[^"]*linux_arm64[^"]*\.tar\.gz' | head -1)
if [ -z "$URL" ]; then
    echo "Couldn't find the download link. Get the linux_arm64 .tar.gz from"
    echo "https://github.com/bluenviron/mediamtx/releases and extract it to /opt/mediamtx"
    exit 1
fi
echo "Downloading $URL"

sudo mkdir -p /opt/mediamtx
curl -L "$URL" | sudo tar -xz -C /opt/mediamtx

sudo tee /etc/systemd/system/mediamtx.service >/dev/null <<'EOF'
[Unit]
Description=MediaMTX streaming server (microscope camera)
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/opt/mediamtx/mediamtx /opt/mediamtx/mediamtx.yml
WorkingDirectory=/opt/mediamtx
Restart=always
RestartSec=2

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now mediamtx
sleep 1
systemctl --no-pager status mediamtx | head -5

IP=$(hostname -I | awk '{print $1}')
echo
echo "MediaMTX is running. When STREAM is on in the camera app:"
echo "  OBS (Media Source):  rtsp://$IP:8554/microscope"
echo "  Any browser:         http://$IP:8889/microscope"
