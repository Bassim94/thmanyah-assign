#!/usr/bin/env bash
# Check the finished setup from the Linux server. Run as root.
# shellcheck disable=SC2016,SC2329  # checks run indirectly, some in a child shell
set -uo pipefail
failed=0
check() {
  local name=$1
  shift
  if "$@" >/dev/null 2>&1; then echo "PASS  $name"; else
    echo "FAIL  $name"
    failed=1
  fi
}
round_trip() {
  local src dst=/mnt/media/.verify.bin result
  src=$(mktemp)
  dd if=/dev/urandom of="$src" bs=1M count=64 status=none
  cp "$src" "$dst" && sync "$dst"
  # Drop the cache so the comparison reads from the Windows server.
  echo 1 >/proc/sys/vm/drop_caches
  cmp "$src" "$dst"
  result=$?
  rm -f "$src" "$dst"
  return "$result"
}
# Succeeds when both directions report the metric with value 1.
both_are_up() { [ "$(curl -fsS "127.0.0.1:9090/api/v1/query?query=sum($1)" | grep -o '"[0-9]*"\]' | tr -dc 0-9)" = 2 ]; }
targets_up() { [ "$(curl -fsS '127.0.0.1:9090/api/v1/query?query=sum(up)' | grep -o '"[0-9]*"\]' | tr -dc 0-9)" = 2 ]; }

ls /mnt/media >/dev/null 2>&1
check "Windows share is mounted over SMB" findmnt -t cifs /mnt/media
check "SMB 3.1.1 with encryption" findmnt -t cifs -O vers=3.1.1,seal /mnt/media
check "fstab entry is valid" findmnt --verify --tab-file /etc/fstab
check "password is not in fstab" bash -c '! grep -q password= /etc/fstab'
check "credentials are root-only" bash -c '[ "$(stat -c %a:%U /etc/smb/media.cred)" = 600:root ]'
check "64 MB written and read back intact" round_trip
check "large-file volume is XFS" findmnt -t xfs /srv/media
check "XFS volume is in fstab" grep -qE '^UUID=[^ ]+ /srv/media xfs ' /etc/fstab
check "Linux share is running and starts at boot" bash -c 'systemctl is-active smbd && systemctl is-enabled smbd'
check "Linux share requires encryption" bash -c '[ "$(testparm -s --parameter-name="server smb encrypt" 2>/dev/null)" = required ]'
check "both connections report up" both_are_up storage_mount_up
check "both connections report writable" both_are_up storage_mount_writable
check "Prometheus reaches both servers" targets_up
check "alert rules are loaded" bash -c 'curl -fsS 127.0.0.1:9090/api/v1/rules | grep -q ServiceLevelAtRisk'
check "Alertmanager is ready" curl -fsS 127.0.0.1:9093/-/ready
check "Grafana is ready" curl -fsS 127.0.0.1:3000/api/health
exit "$failed"
