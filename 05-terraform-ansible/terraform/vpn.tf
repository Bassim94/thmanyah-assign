# ---------- The plan ----------

locals {
  secrets = "${path.module}/../secrets"

  # The VPN has its own small network: one address for each side.
  vpn_server = "10.99.0.1"
  vpn_client = "10.99.0.2"
  vpn_port   = local.open_to_internet.vpn.port

  # The VPN server runs this once, when it starts for the first time.
  vpn_setup = <<-EOT
    #!/bin/bash
    set -eu
    umask 077

    until dnf install -y wireguard-tools iptables-nft; do sleep 5; done

    # Get the private key from the AWS parameter store.
    until aws ssm get-parameter --region eu-central-1 --with-decryption \
      --name ${aws_ssm_parameter.vpn_key.name} \
      --query Parameter.Value --output text > /etc/wireguard/server.key
    do sleep 5; done

    # ip_forward: pass traffic on to the other networks.
    # MASQUERADE: the other servers see this server's address, not the PC's.
    cat > /etc/wireguard/wg0.conf <<CONFIG
    [Interface]
    Address = ${local.vpn_server}/24
    ListenPort = ${local.vpn_port}
    PostUp = wg set %i private-key /etc/wireguard/server.key
    PostUp = sysctl -w net.ipv4.ip_forward=1
    PostUp = iptables -t nat -A POSTROUTING -s ${local.vpn_client} -j MASQUERADE
    PostDown = iptables -t nat -D POSTROUTING -s ${local.vpn_client} -j MASQUERADE

    [Peer]
    PublicKey = ${trimspace(file("${local.secrets}/vpn-client.pub"))}
    AllowedIPs = ${local.vpn_client}/32
    CONFIG

    systemctl enable --now wg-quick@wg0
  EOT

  # The PC uses this. Only traffic for our three networks goes through the VPN.
  vpn_client_config = <<-EOT
    [Interface]
    Address = ${local.vpn_client}/24
    PostUp = wg set %i private-key /secrets/vpn-client.key

    [Peer]
    PublicKey = ${trimspace(file("${local.secrets}/vpn-server.pub"))}
    Endpoint = ${aws_instance.vpn.public_ip}:${local.vpn_port}
    AllowedIPs = ${local.vpn_server}/32, ${join(", ", values(local.vpcs))}
    PersistentKeepalive = 25
  EOT
}

# ---------- The resources ----------

# The server's private key, encrypted. "value_wo" keeps it out of Terraform's files.
resource "aws_ssm_parameter" "vpn_key" {
  name             = "/thmanyah/vpn/server-key"
  type             = "SecureString"
  value_wo         = trimspace(file("${local.secrets}/vpn-server.key"))
  value_wo_version = 1
}

# The VPN server may read this one key and nothing else in AWS.
resource "aws_iam_role" "vpn" {
  name = "thmanyah-vpn"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "ec2.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "vpn" {
  name = "read-vpn-key"
  role = aws_iam_role.vpn.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "ssm:GetParameter"
      Resource = aws_ssm_parameter.vpn_key.arn
    }]
  })
}

resource "aws_iam_instance_profile" "vpn" {
  name = "thmanyah-vpn"
  role = aws_iam_role.vpn.name
}

resource "aws_instance" "vpn" {
  depends_on = [aws_route.this, aws_route_table_association.this, aws_iam_role_policy.vpn]

  ami                         = data.aws_ssm_parameter.amazon_linux.insecure_value
  instance_type               = "t4g.micro"
  subnet_id                   = aws_subnet.this["vpn-a"].id
  private_ip                  = "10.10.10.10"
  associate_public_ip_address = true
  vpc_security_group_ids      = [aws_security_group.this["vpn"].id]
  key_name                    = aws_key_pair.ansible.key_name
  iam_instance_profile        = aws_iam_instance_profile.vpn.name

  # Linux needs Linux line endings, so remove the Windows ones.
  user_data                   = replace(local.vpn_setup, "\r", "")
  user_data_replace_on_change = true

  credit_specification {
    cpu_credits = "standard"
  }

  metadata_options {
    http_tokens = "required"
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 8
    encrypted   = true
  }

  tags        = { Name = "thmanyah-vpn" }
  volume_tags = { Name = "thmanyah-vpn" }

  lifecycle {
    ignore_changes = [ami]
  }
}

# The settings file for the PC. The private key is not inside it.
resource "local_file" "vpn_client" {
  filename        = "${local.secrets}/wg0.conf"
  content         = replace(local.vpn_client_config, "\r", "")
  file_permission = "0600"
}