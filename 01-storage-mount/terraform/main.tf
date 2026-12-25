locals {
  name       = "thmanyah-storage"
  windows_ip = "10.50.1.10"
  linux_ip   = "10.50.1.20"

  # svc_media: Windows account Linux connects with. svc_share: the reverse.
  smb_accounts = toset(["svc_media", "svc_share"])
  src          = "${path.module}/.."

  # Files placed on the Linux server at first boot.
  linux_files = {
    "/opt/storage/create-xfs-volume.sh"                               = { src = "linux/create-xfs-volume.sh", mode = "0755" }
    "/opt/storage/setup-share.sh"                                     = { src = "linux/setup-share.sh", mode = "0755" }
    "/opt/storage/smb.conf"                                           = { src = "linux/smb.conf", mode = "0644" }
    "/opt/storage/setup-mount.sh"                                     = { src = "linux/setup-mount.sh", mode = "0755" }
    "/opt/storage/check-mount.sh"                                     = { src = "linux/check-mount.sh", mode = "0755" }
    "/etc/systemd/system/check-mount.service"                         = { src = "linux/check-mount.service", mode = "0644" }
    "/etc/systemd/system/check-mount.timer"                           = { src = "linux/check-mount.timer", mode = "0644" }
    "/opt/storage/tests/verify.sh"                                    = { src = "tests/verify.sh", mode = "0755" }
    "/opt/storage/tests/large-file.sh"                                = { src = "tests/large-file.sh", mode = "0755" }
    "/opt/monitoring/docker-compose.yml"                              = { src = "monitoring/docker-compose.yml", mode = "0644" }
    "/opt/monitoring/prometheus.yml"                                  = { src = "monitoring/prometheus.yml", mode = "0644" }
    "/opt/monitoring/alerts.yml"                                      = { src = "monitoring/alerts.yml", mode = "0644" }
    "/opt/monitoring/grafana/provisioning/datasources/prometheus.yml" = { src = "monitoring/grafana/provisioning/datasources/prometheus.yml", mode = "0644" }
    "/opt/monitoring/grafana/provisioning/dashboards/storage.yml"     = { src = "monitoring/grafana/provisioning/dashboards/storage.yml", mode = "0644" }
    "/opt/monitoring/grafana/dashboards/storage.json"                 = { src = "monitoring/grafana/dashboards/storage.json", mode = "0644" }
  }

  linux_cloud_config = {
    write_files = concat(
      [for path, f in local.linux_files : {
        path        = path
        permissions = f.mode
        encoding    = "gz+b64"
        content     = base64gzip(file("${local.src}/${f.src}"))
      }],
      [{
        path        = "/opt/monitoring/alertmanager.yml"
        permissions = "0644"
        encoding    = "gz+b64"
        content = base64gzip(templatefile("${local.src}/monitoring/alertmanager.yml.tftpl", {
          region    = var.aws_region
          topic_arn = aws_sns_topic.alerts.arn
        }))
      }]
    )
    # Share first, then mount: each server waits for the other one's share.
    runcmd = [join(" && ", [
      "/opt/storage/setup-share.sh ${local.windows_ip} ${var.aws_region} ${aws_ssm_parameter.password["svc_share"].name}",
      "/opt/storage/setup-mount.sh ${local.windows_ip} ${var.aws_region} ${aws_ssm_parameter.password["svc_media"].name}",
    ])]
  }
}

# --- Images (latest patched versions published by AWS and Canonical) ---

data "aws_ssm_parameter" "windows_ami" {
  name = "/aws/service/ami-windows-latest/Windows_Server-2022-English-Core-Base"
}

data "aws_ssm_parameter" "ubuntu_ami" {
  name = "/aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id"
}

# --- Network ---

resource "aws_vpc" "this" {
  cidr_block           = "10.50.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = local.name }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = local.name }
}

resource "aws_subnet" "this" {
  vpc_id            = aws_vpc.this.id
  cidr_block        = "10.50.1.0/24"
  availability_zone = "${var.aws_region}a"
  tags              = { Name = local.name }
}

resource "aws_route_table" "this" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = local.name }

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.this.id
  }
}

resource "aws_route_table_association" "this" {
  subnet_id      = aws_subnet.this.id
  route_table_id = aws_route_table.this.id
}

# Neither server accepts anything from the internet. Administration goes through
# SSM Session Manager, which only needs outbound HTTPS.
resource "aws_security_group" "linux" {
  name        = "${local.name}-linux"
  description = "Linux server: SMB from the Windows server only"
  vpc_id      = aws_vpc.this.id
}

resource "aws_security_group" "windows" {
  name        = "${local.name}-windows"
  description = "Windows server: SMB and metrics from the Linux server only"
  vpc_id      = aws_vpc.this.id
}

resource "aws_vpc_security_group_ingress_rule" "windows" {
  for_each = { smb = 445, metrics = 9182 }

  security_group_id            = aws_security_group.windows.id
  referenced_security_group_id = aws_security_group.linux.id
  description                  = "${each.key} from the Linux server"
  ip_protocol                  = "tcp"
  from_port                    = each.value
  to_port                      = each.value
}

resource "aws_vpc_security_group_ingress_rule" "linux_smb" {
  security_group_id            = aws_security_group.linux.id
  referenced_security_group_id = aws_security_group.windows.id
  description                  = "smb from the Windows server"
  ip_protocol                  = "tcp"
  from_port                    = 445
  to_port                      = 445
}

resource "aws_vpc_security_group_egress_rule" "all" {
  for_each = { linux = aws_security_group.linux.id, windows = aws_security_group.windows.id }

  security_group_id = each.value
  description       = "Outbound: SSM, packages, SMB"
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}

# --- SMB passwords, one per direction: generated in memory, never written to Terraform state ---

ephemeral "random_password" "smb" {
  for_each = local.smb_accounts

  length  = 32
  special = false
  # Guarantees Windows password complexity.
  min_lower   = 4
  min_upper   = 4
  min_numeric = 4
}

resource "aws_ssm_parameter" "password" {
  for_each = local.smb_accounts

  name             = "/${local.name}/${each.key}"
  description      = "Password of the ${each.key} SMB account"
  type             = "SecureString"
  value_wo         = ephemeral.random_password.smb[each.key].result
  value_wo_version = 1
}

# --- Alert delivery ---

resource "aws_sns_topic" "alerts" {
  name = "${local.name}-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  count = var.alert_email == "" ? 0 : 1

  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

# --- Instance permissions ---

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "server" {
  for_each = toset(["windows", "linux"])

  statement {
    actions   = ["ssm:GetParameter"]
    resources = [for p in aws_ssm_parameter.password : p.arn]
  }

  dynamic "statement" {
    for_each = each.key == "linux" ? [1] : []
    content {
      actions   = ["sns:Publish"]
      resources = [aws_sns_topic.alerts.arn]
    }
  }
}

resource "aws_iam_role" "server" {
  for_each = toset(["windows", "linux"])

  name               = "${local.name}-${each.key}"
  assume_role_policy = data.aws_iam_policy_document.assume.json
}

resource "aws_iam_role_policy" "server" {
  for_each = aws_iam_role.server

  name   = "storage"
  role   = each.value.id
  policy = data.aws_iam_policy_document.server[each.key].json
}

resource "aws_iam_role_policy_attachment" "ssm" {
  for_each = aws_iam_role.server

  role       = each.value.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_instance_profile" "server" {
  for_each = aws_iam_role.server

  name = each.value.name
  role = each.value.name

  # Permissions must exist before a server boots and asks for the password.
  depends_on = [aws_iam_role_policy.server, aws_iam_role_policy_attachment.ssm]
}

# --- Servers ---

resource "aws_instance" "windows" {
  ami                         = data.aws_ssm_parameter.windows_ami.insecure_value
  instance_type               = var.instance_type
  subnet_id                   = aws_subnet.this.id
  private_ip                  = local.windows_ip
  associate_public_ip_address = true
  vpc_security_group_ids      = [aws_security_group.windows.id]
  iam_instance_profile        = aws_iam_instance_profile.server["windows"].name
  user_data_replace_on_change = true

  user_data = join("\n", [
    "<powershell>",
    templatefile("${local.src}/windows/setup-share.ps1.tftpl", {
      region          = var.aws_region
      media_parameter = aws_ssm_parameter.password["svc_media"].name
      share_parameter = aws_ssm_parameter.password["svc_share"].name
      linux_ip        = local.linux_ip
      check_script    = file("${local.src}/windows/check-mount.ps1")
    }),
    "</powershell>",
  ])

  metadata_options {
    http_tokens = "required"
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 30
    encrypted   = true
  }

  ebs_block_device {
    device_name = "xvdf"
    volume_type = "gp3"
    volume_size = var.share_volume_gb
    encrypted   = true
  }

  tags       = { Name = "${local.name}-windows" }
  depends_on = [aws_route_table_association.this, aws_vpc_security_group_egress_rule.all]

  # A newer image should not rebuild a running server.
  lifecycle { ignore_changes = [ami] }
}

resource "aws_instance" "linux" {
  ami                         = data.aws_ssm_parameter.ubuntu_ami.insecure_value
  instance_type               = var.instance_type
  subnet_id                   = aws_subnet.this.id
  private_ip                  = local.linux_ip
  associate_public_ip_address = true
  vpc_security_group_ids      = [aws_security_group.linux.id]
  iam_instance_profile        = aws_iam_instance_profile.server["linux"].name
  user_data_base64            = base64gzip("#cloud-config\n${yamlencode(local.linux_cloud_config)}")
  user_data_replace_on_change = true

  metadata_options {
    http_tokens = "required"
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 20
    encrypted   = true
  }

  # Formatted as XFS by create-xfs-volume.sh.
  ebs_block_device {
    device_name = "/dev/sdf"
    volume_type = "gp3"
    volume_size = var.xfs_volume_gb
    encrypted   = true
  }

  tags       = { Name = "${local.name}-linux" }
  depends_on = [aws_route_table_association.this, aws_vpc_security_group_egress_rule.all]

  lifecycle { ignore_changes = [ami] }
}
