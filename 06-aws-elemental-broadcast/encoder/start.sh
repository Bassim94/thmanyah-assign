#!/bin/sh
# Waits for OBS, turns its picture into HEVC and sends it on.

# The password of the line to AWS. It is made once, on the first start.
if [ ! -s /secrets/passphrase ]; then
  tr -dc 'A-Za-z0-9' < /dev/urandom | head -c 32 > /secrets/passphrase
fi

# live.py gives the address in AWS. Without it, the result is saved on this PC.
# The latency gives the line 4 seconds to repair lost packets.
if [ -n "$TARGET" ]; then
  set -- -passphrase "$(cat /secrets/passphrase)" -pbkeylen 32 -latency 4000000 "$TARGET"
else
  set -- -y /recordings/test.ts
fi

# Video: HEVC, 1920x1080, 30 pictures a second, 15 Mbps constant.
# Audio: AAC, 192 kbps, exactly as OBS sends it.
exec ffmpeg -hide_banner -listen 1 -i rtmp://0.0.0.0:1935/live/obs \
  -map 0:v -map 0:a \
  -c:v libx265 -preset ultrafast -pix_fmt yuv420p -s 1920x1080 -r 30 \
  -b:v 15M -maxrate 15M -bufsize 15M \
  -x265-params log-level=warning:pools=16:keyint=60:min-keyint=60:scenecut=0:open-gop=0:hrd=1:strict-cbr=1:repeat-headers=1 \
  -c:a copy \
  -f mpegts "$@"
