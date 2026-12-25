#!/usr/bin/env bash
# Probe the SMB mount and publish the result as Prometheus metrics.
# A plain "is it mounted" check is not enough: a dead server can leave the
# mount listed but unusable, so this reads and writes through it with a timeout.
set -uo pipefail

MOUNT_POINT=${1:-/mnt/media}
LABELS='{direction="windows-to-linux"}'
OUTPUT=${2:-/var/lib/node_exporter/storage_mount.prom}
LIMIT=(timeout -k 2 8)

up=0 writable=0 size=0 avail=0
start=$(date +%s.%N)
# Listing the directory also triggers the automount after an outage.
if "${LIMIT[@]}" ls "$MOUNT_POINT" >/dev/null 2>&1 &&
  findmnt -t cifs "$MOUNT_POINT" >/dev/null &&
  usage=$("${LIMIT[@]}" df -B1 --output=size,avail "$MOUNT_POINT" 2>/dev/null | tail -n 1); then
  up=1
  read -r size avail <<<"$usage"
  probe="$MOUNT_POINT/.mount-probe"
  # shellcheck disable=SC2016  # expanded by the inner shell
  "${LIMIT[@]}" bash -c 'date >"$1" && rm -f "$1"' _ "$probe" 2>/dev/null && writable=1
fi
end=$(date +%s.%N)

read -r bytes_read bytes_written < <(
  awk '/Bytes read:/ {r += $3; w += $6} END {printf "%.0f %.0f\n", r, w}' /proc/fs/cifs/Stats 2>/dev/null || echo "0 0"
)

tmp=$(mktemp "$OUTPUT.XXXXXX")
cat >"$tmp" <<METRICS
# HELP storage_mount_up 1 if the mount answers a read within the time limit.
# TYPE storage_mount_up gauge
storage_mount_up$LABELS $up
# HELP storage_mount_writable 1 if a small file can be written and removed.
# TYPE storage_mount_writable gauge
storage_mount_writable$LABELS $writable
# HELP storage_mount_probe_seconds Time taken by the whole check.
# TYPE storage_mount_probe_seconds gauge
storage_mount_probe_seconds$LABELS $(awk -v a="$start" -v b="$end" 'BEGIN {printf "%.3f", b - a}')
# HELP storage_mount_size_bytes Capacity seen through the mount, 0 when down.
# TYPE storage_mount_size_bytes gauge
storage_mount_size_bytes$LABELS $size
# HELP storage_mount_avail_bytes Free space seen through the mount, 0 when down.
# TYPE storage_mount_avail_bytes gauge
storage_mount_avail_bytes$LABELS $avail
# HELP storage_mount_read_bytes_total Bytes read over SMB.
# TYPE storage_mount_read_bytes_total counter
storage_mount_read_bytes_total$LABELS ${bytes_read:-0}
# HELP storage_mount_written_bytes_total Bytes written over SMB.
# TYPE storage_mount_written_bytes_total counter
storage_mount_written_bytes_total$LABELS ${bytes_written:-0}
# HELP storage_mount_last_check_timestamp_seconds When this check last finished.
# TYPE storage_mount_last_check_timestamp_seconds gauge
storage_mount_last_check_timestamp_seconds$LABELS $(date +%s)
METRICS
chmod 0644 "$tmp"
mv "$tmp" "$OUTPUT"
