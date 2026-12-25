#!/usr/bin/env bash
# Direction 2, Linux to Windows: XFS volume for large files, shared over SMB.
# Runs as root at first boot and is safe to run again.
#
# Usage: setup-share.sh <windows-ip> <aws-region> <password-parameter-name>
set -euo pipefail

WINDOWS_IP=$1
REGION=$2
PARAMETER=$3
VOLUME=/srv/media
SHARE=$VOLUME/share
HERE=$(dirname "$(readlink -f "$0")")

export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=300 update -q
apt-get -o DPkg::Lock::Timeout=300 install -yq xfsprogs samba
command -v aws >/dev/null || snap install aws-cli --classic
export PATH="$PATH:/snap/bin"

# Use the one disk without partitions, data or a mount. create-xfs-volume.sh
# checks again and refuses anything that is not empty.
if ! findmnt -t xfs "$VOLUME" >/dev/null; then
  empty=()
  while read -r disk; do
    if [ "$(lsblk -n -o NAME "$disk" | wc -l)" -eq 1 ] && [ -z "$(wipefs --no-act "$disk")" ]; then
      empty+=("$disk")
    fi
  done < <(lsblk -dnp -o NAME,TYPE | awk '$2 == "disk" {print $1}')
  [ "${#empty[@]}" -eq 1 ] || {
    echo "expected exactly one empty disk, found ${#empty[@]}: ${empty[*]:-none}" >&2
    exit 1
  }
  "$HERE/create-xfs-volume.sh" --device "${empty[0]}" --mount-point "$VOLUME" --apply
fi

# Account for the share only: no shell, no home directory, no Linux password.
id svc_share >/dev/null 2>&1 ||
  useradd --system --user-group --no-create-home --shell /usr/sbin/nologin svc_share
password=$(aws ssm get-parameter --region "$REGION" --name "$PARAMETER" \
  --with-decryption --query Parameter.Value --output text)
printf '%s\n%s\n' "$password" "$password" | smbpasswd -s -a svc_share
unset password
install -d -m 2770 -o svc_share -g svc_share "$SHARE"

[ -e /etc/samba/smb.conf.orig ] || cp -p /etc/samba/smb.conf /etc/samba/smb.conf.orig
sed "s/__WINDOWS_IP__/$WINDOWS_IP/" "$HERE/smb.conf" >/etc/samba/smb.conf
testparm -s >/dev/null

# If the volume is missing, do not offer an empty folder from the system disk.
install -d /etc/systemd/system/smbd.service.d
printf '[Unit]\nRequiresMountsFor=%s\n' "$VOLUME" >/etc/systemd/system/smbd.service.d/volume.conf
systemctl daemon-reload
systemctl enable smbd
systemctl restart smbd
echo "Linux share ready."
