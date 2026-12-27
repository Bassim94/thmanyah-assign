# ---------- The plan ----------

locals {
  # Which of our servers may connect to which. Everything else is blocked.
  allowed = {
    web-to-app = { from = "web", to = "app", port = 8080 }
    app-to-db  = { from = "app", to = "db", port = 5432 }
    vpn-to-web = { from = "vpn", to = "web", port = 22 }
    vpn-to-app = { from = "vpn", to = "app", port = 22 }
    vpn-to-db  = { from = "vpn", to = "db", port = 22 }
  }

  # What the internet may open. SSH (port 22) is not here on purpose.
  open_to_internet = {
    web = { protocol = "tcp", port = 80 }
    vpn = { protocol = "udp", port = 51820 }
  }
}

# ---------- The resources ----------

# One firewall per tier. A new firewall blocks everything.
resource "aws_security_group" "this" {
  for_each = local.tiers

  name        = "thmanyah-${each.key}"
  description = "Firewall for the ${each.key} tier"
  vpc_id      = aws_vpc.this[each.value].id
  tags        = { Name = "thmanyah-${each.key}" }
}

# Each allowed connection needs two rules: out of one server, into the other.
resource "aws_vpc_security_group_egress_rule" "allowed" {
  for_each   = local.allowed
  depends_on = [aws_vpc_peering_connection.this]

  security_group_id            = aws_security_group.this[each.value.from].id
  referenced_security_group_id = aws_security_group.this[each.value.to].id
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
  tags                         = { Name = each.key }
}

resource "aws_vpc_security_group_ingress_rule" "allowed" {
  for_each   = local.allowed
  depends_on = [aws_vpc_peering_connection.this]

  security_group_id            = aws_security_group.this[each.value.to].id
  referenced_security_group_id = aws_security_group.this[each.value.from].id
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
  tags                         = { Name = each.key }
}

resource "aws_vpc_security_group_ingress_rule" "internet" {
  for_each = local.open_to_internet

  security_group_id = aws_security_group.this[each.key].id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = each.value.protocol
  from_port         = each.value.port
  to_port           = each.value.port
  tags              = { Name = "internet-to-${each.key}" }
}

# Downloading packages (HTTPS). Web and vpn use the internet,
# app and db can reach only S3, through the private path.
resource "aws_vpc_security_group_egress_rule" "packages_internet" {
  for_each = toset(["web", "vpn"])

  security_group_id = aws_security_group.this[each.key].id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  tags              = { Name = "${each.key}-to-internet" }
}

resource "aws_vpc_security_group_egress_rule" "packages_s3" {
  for_each = { app = "apps", db = "dbs" }

  security_group_id = aws_security_group.this[each.key].id
  prefix_list_id    = aws_vpc_endpoint.s3[each.value].prefix_list_id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  tags              = { Name = "${each.key}-to-s3" }
}