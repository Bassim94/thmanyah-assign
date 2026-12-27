# ---------- The plan ----------

locals {
  # One server per tier, each with a fixed private address.
  servers = {
    web = { subnet = "web-a", ip = "10.10.1.10", public = true }
    app = { subnet = "app-a", ip = "10.20.1.10", public = false }
    db  = { subnet = "db-a", ip = "10.30.1.10", public = false }
  }
}

# ---------- The resources ----------

# The newest Amazon Linux 2023 image.
data "aws_ssm_parameter" "amazon_linux" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

# Only the public half of the key goes to AWS. The private half stays on the PC.
resource "aws_key_pair" "ansible" {
  key_name   = "thmanyah-ansible"
  public_key = file("${path.module}/../secrets/ansible.pub")
}

resource "aws_instance" "this" {
  for_each   = local.servers
  depends_on = [aws_route.this, aws_route_table_association.this]

  ami                         = data.aws_ssm_parameter.amazon_linux.insecure_value
  instance_type               = "t4g.micro"
  subnet_id                   = aws_subnet.this[each.value.subnet].id
  private_ip                  = each.value.ip
  associate_public_ip_address = each.value.public
  vpc_security_group_ids      = [aws_security_group.this[each.key].id]
  key_name                    = aws_key_pair.ansible.key_name

  # No extra charge when the processor is busy.
  credit_specification {
    cpu_credits = "standard"
  }

  # Only the newer, safer way to read the server's own details.
  metadata_options {
    http_tokens = "required"
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 8
    encrypted   = true
  }

  tags        = { Name = "thmanyah-${each.key}" }
  volume_tags = { Name = "thmanyah-${each.key}" }

  # A newer image must not replace a server that is already running.
  lifecycle {
    ignore_changes = [ami]
  }
}

output "servers" {
  value = {
    for name, server in aws_instance.this :
    name => { private = server.private_ip, public = server.public_ip }
  }
}