# Runs each time the workstation starts.
set -eu
umask 077

# Make one key pair for each side of the VPN, the first time only.
for side in vpn-server vpn-client; do
  if [ ! -s "/secrets/$side.key" ]; then
    wg genkey > "/secrets/$side.key"
    wg pubkey < "/secrets/$side.key" > "/secrets/$side.pub"
  fi
done

# SSH settings for our servers. SSH wants a private copy of the key.
mkdir -p /root/.ssh
cp /secrets/ansible /root/.ssh/id_ed25519
cat > /root/.ssh/config <<'CONFIG'
Host 10.*
  User ec2-user
  StrictHostKeyChecking accept-new
  ConnectTimeout 10
  WarnWeakCrypto no
CONFIG

# Terraform writes wg0.conf after it creates the VPN server.
if [ -f /secrets/wg0.conf ]; then
  cp /secrets/wg0.conf /etc/wireguard/wg0.conf
  wg-quick up wg0
  echo "The VPN is on."
else
  echo "The keys are ready. The VPN is off until Terraform creates the server."
fi

exec sleep infinity