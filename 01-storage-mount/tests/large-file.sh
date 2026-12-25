#!/usr/bin/env bash
# Create a 2 TB file on the shared XFS volume. Run as root.
# The file is sparse: it has the full size but uses almost no disk space. This
# proves the size limit, not the speed of writing 2 TB.
#
# Usage: large-file.sh create | remove
set -euo pipefail
file=/srv/media/share/large-file.bin

case "${1:-}" in
  create)
    [ "$(findmnt -n -o FSTYPE --target "$(dirname "$file")")" = xfs ]
    rm -f "$file"
    truncate -s 2T "$file"
    # Real data beyond the 1 TB point, read back directly below.
    printf 'data past 1 TB' | dd of="$file" bs=1M seek=1500000 conv=notrunc,fsync status=none
    chown svc_share:svc_share "$file"
    chmod 0660 "$file"
    text=$(dd if="$file" iflag=skip_bytes,count_bytes skip=$((1500000 * 1024 ** 2)) count=14 status=none)
    [ "$text" = "data past 1 TB" ]
    size=$(stat -c %s "$file")
    [ "$size" -eq $((2 * 1024 ** 4)) ]
    echo "XFS file size: $(numfmt --to=iec "$size"), disk used: $(du -h "$file" | cut -f1)"
    ;;
  remove) rm -f "$file" ;;
  *)
    echo "usage: $0 create|remove" >&2
    exit 2
    ;;
esac
