#!/usr/bin/env bash
# Report whether each mount is present and readable, as Node Exporter metrics.
#
# Usage: check-storage-mounts.sh PATH:FSTYPE [PATH:FSTYPE ...]
# Run by check-storage-mounts.timer. TEXTFILE_DIR overrides the output folder.
set -euo pipefail

out_dir="${TEXTFILE_DIR:-/var/lib/prometheus/node-exporter}"
(($#)) || { echo "usage: $0 PATH:FSTYPE [...]" >&2; exit 2; }

tmp="$(mktemp "$out_dir/.storage_mounts.XXXXXX")"
trap 'rm -f "$tmp"' EXIT

{
  echo "# HELP storage_mount_up 1 if the mount is present, readable and of the expected type."
  echo "# TYPE storage_mount_up gauge"
  for entry in "$@"; do
    path="${entry%:*}" fstype="${entry##*:}" up=0
    # Listing the directory triggers the automount; the timeout covers a dead server.
    if timeout -k 2 15 ls -- "$path" >/dev/null 2>&1 &&
      findmnt -n -t "$fstype" --mountpoint "$path" >/dev/null; then
      up=1
    fi
    echo "storage_mount_up{mountpoint=\"$path\",expected_fstype=\"$fstype\"} $up"
  done
} >"$tmp"

chmod 0644 "$tmp"
mv "$tmp" "$out_dir/storage_mounts.prom"
