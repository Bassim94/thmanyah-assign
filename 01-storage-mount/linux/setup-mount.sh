#!/usr/bin/env bash
# Direction 1, Windows to Linux: persistent SMB mount, mount check and monitoring.
# Runs as root at first boot and is safe to run again.
#
# Usage: setup-mount.sh <windows-ip> <aws-region> <password-parameter-name>
set -euo pipefail

SERVER_IP=$1
REGION=$2
PARAMETER=$3
MOUNT_POINT=/mnt/media
CREDENTIALS=/etc/smb/media.cred

export DEBIAN_FRONTEND=noninteractive
apt-get -o DPkg::Lock::Timeout=300 update -q
apt-get -o DPkg::Lock::Timeout=300 install -yq cifs-utils sysstat docker.io docker-compose-v2
# The cifs module ships separately from the base AWS kernel on some Ubuntu builds.
modprobe cifs 2>/dev/null || {
  apt-get install -yq "linux-modules-extra-$(uname -r)" linux-modules-extra-aws
  modprobe cifs
}
command -v aws >/dev/null || snap install aws-cli --classic
export PATH="$PATH:/snap/bin"

# A name keeps fstab and Prometheus independent of the address.
grep -q ' storage-win$' /etc/hosts || echo "$SERVER_IP storage-win" >>/etc/hosts

# The password goes from Parameter Store to a root-only file, never to fstab.
install -d -m 0700 /etc/smb
password=$(aws ssm get-parameter --region "$REGION" --name "$PARAMETER" \
  --with-decryption --query Parameter.Value --output text)
(umask 077 && printf 'username=svc_media\npassword=%s\n' "$password" >"$CREDENTIALS")
unset password

# _netdev, nofail      wait for the network; never block boot if the server is down
# x-systemd.automount  mount on first access and again after an outage
# vers=3.1.1, seal     current SMB dialect with encryption in transit
options="credentials=$CREDENTIALS,vers=3.1.1,seal,uid=1000,gid=1000"
options+=",file_mode=0664,dir_mode=0775,_netdev,nofail"
options+=",x-systemd.automount,x-systemd.mount-timeout=30"
install -d "$MOUNT_POINT"
sed -i "\|[[:space:]]${MOUNT_POINT}[[:space:]]|d" /etc/fstab
echo "//storage-win/media $MOUNT_POINT cifs $options 0 0" >>/etc/fstab
systemctl daemon-reload

echo "Waiting for the Windows share (up to 15 minutes)..."
for _ in $(seq 90); do
  timeout 5 bash -c '</dev/tcp/storage-win/445' 2>/dev/null && break
  sleep 10
done
systemctl start mnt-media.automount

install -d /var/lib/node_exporter
systemctl enable --now check-mount.timer
docker compose -f /opt/monitoring/docker-compose.yml up -d

timeout 60 ls "$MOUNT_POINT" >/dev/null
findmnt -t cifs "$MOUNT_POINT"
touch /opt/storage/setup-complete
echo "Setup complete."
