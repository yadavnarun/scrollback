#!/bin/sh
# Runtime packages and the `app` user, shared by the cpu (Debian) and cuda (Ubuntu) images.
set -eu
export DEBIAN_FRONTEND=noninteractive
apt-get update
# ffmpeg: media and audio; tini: PID 1 (signals, zombies); libgl1 + libglib2.0-0: OpenCV (RapidOCR's opencv-python);
# libgomp1: OpenMP for the CPU inference libraries.
apt-get install -y --no-install-recommends ca-certificates ffmpeg tini libgl1 libglib2.0-0 libgomp1
rm -rf /var/lib/apt/lists/*
groupadd --system --gid 10001 app
useradd --system --uid 10001 --gid app --home-dir /home/app --create-home --shell /usr/sbin/nologin app
mkdir -p /data /models /config
chown app:app /data /models /config
