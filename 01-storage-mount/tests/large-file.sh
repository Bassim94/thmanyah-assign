#!/usr/bin/env bash
# Show that XFS accepts a file larger than 1 TB. Run as root.
# The file is sparse, so it has a 2 TB size but uses almost no disk space.
# This proves the size limit, not the speed of writing 2 TB.
set -euo pipefail
work=$(mktemp -d)
trap 'umount "$work/mnt" 2>/dev/null || true; rm -rf "$work"' EXIT

truncate -s 1G "$work/disk.img"
mkfs.xfs -q "$work/disk.img"
mkdir "$work/mnt"
mount -o loop "$work/disk.img" "$work/mnt"

truncate -s 2T "$work/mnt/big.bin"
# Write and read back real data beyond the 1 TB point.
echo "data past 1 TB" | dd of="$work/mnt/big.bin" bs=1M seek=1500000 conv=notrunc status=none
text=$(dd if="$work/mnt/big.bin" iflag=skip_bytes,count_bytes skip=$((1500000 * 1024 ** 2)) count=14 status=none)
[ "$text" = "data past 1 TB" ]
echo "Read back: $text"
[ "$(stat -c %s "$work/mnt/big.bin")" -eq $((2 * 1024 ** 4)) ]
echo "PASS  XFS file size: $(numfmt --to=iec "$(stat -c %s "$work/mnt/big.bin")"), disk used: $(du -h "$work/mnt/big.bin" | cut -f1)"
