#!/usr/bin/env bash
# Format an empty disk as XFS and mount it persistently by UUID.
#
# Target:  Ubuntu 24.04, run as root. Requires xfsprogs.
# Preview: sudo ./create-xfs-volume.sh --device /dev/nvme1n1 --mount-point /srv/media
# Apply:   add --apply
#
# Refuses any device that is mounted, partitioned or already holds data.
# Rollback: umount the mount point and restore the /etc/fstab backup it prints.
set -euo pipefail

die() { echo "error: $*" >&2; exit 1; }

device="" mount_point="" label="media" apply=false
while (($#)); do
  case "$1" in
    --device)      device="${2:?--device needs a value}"; shift 2 ;;
    --mount-point) mount_point="${2:?--mount-point needs a value}"; shift 2 ;;
    --label)       label="${2:?--label needs a value}"; shift 2 ;;
    --apply)       apply=true; shift ;;
    *)             die "unknown option: $1" ;;
  esac
done

[[ $EUID -eq 0 ]] || die "run as root"
command -v mkfs.xfs >/dev/null || die "mkfs.xfs not found; install xfsprogs"
[[ -b "$device" ]] || die "not a block device: '$device'"
[[ "$mount_point" == /?* && "$mount_point" != *[[:space:]]* ]] || die "--mount-point must be an absolute path without spaces"
((${#label} <= 12)) || die "XFS labels are limited to 12 characters"

[[ "$(lsblk -n -o NAME "$device" | wc -l)" -eq 1 ]] || die "$device has partitions or child devices"
[[ -z "$(lsblk -n -o MOUNTPOINT "$device" | tr -d '[:space:]')" ]] || die "$device is mounted"
signatures="$(wipefs --no-act "$device")"
[[ -z "$signatures" ]] || die "$device already contains data: $signatures"
if mountpoint -q "$mount_point"; then die "$mount_point is already in use"; fi
if findmnt --fstab --mountpoint "$mount_point" >/dev/null; then
  die "$mount_point is already in /etc/fstab"
fi

lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINT,MODEL "$device"
echo "Plan: format $device as XFS (label $label) and mount it at $mount_point"
if ! $apply; then
  echo "Preview only, nothing changed. Add --apply to continue."
  exit 0
fi

mkfs.xfs -L "$label" "$device"
uuid="$(blkid -p -s UUID -o value "$device")"
[[ -n "$uuid" ]] || die "could not read the new filesystem UUID"

backup="/etc/fstab.$(date +%Y%m%d-%H%M%S).bak"
cp -p /etc/fstab "$backup"
echo "Saved $backup"
mkdir -p "$mount_point"
printf 'UUID=%s %s xfs defaults,noatime,nofail 0 0\n' "$uuid" "$mount_point" >>/etc/fstab
if command -v systemctl >/dev/null && [[ -d /run/systemd/system ]]; then systemctl daemon-reload; fi
mount "$mount_point"

findmnt "$mount_point"
xfs_info "$mount_point"
