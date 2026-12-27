# ---------- The plan ----------

locals {
  # Three separate networks. The addresses must not overlap.
  vpcs = {
    public = "10.10.0.0/16"
    apps   = "10.20.0.0/16"
    dbs    = "10.30.0.0/16"
  }

  # Smaller networks inside each VPC. Zones a and b are separate data centers.
  subnets = {
    web-a = { vpc = "public", tier = "web", cidr = "10.10.1.0/24", zone = "a" }
    web-b = { vpc = "public", tier = "web", cidr = "10.10.2.0/24", zone = "b" }
    vpn-a = { vpc = "public", tier = "vpn", cidr = "10.10.10.0/24", zone = "a" }
    app-a = { vpc = "apps", tier = "app", cidr = "10.20.1.0/24", zone = "a" }
    app-b = { vpc = "apps", tier = "app", cidr = "10.20.2.0/24", zone = "b" }
    db-a  = { vpc = "dbs", tier = "db", cidr = "10.30.1.0/24", zone = "a" }
    db-b  = { vpc = "dbs", tier = "db", cidr = "10.30.2.0/24", zone = "b" }
  }

  # Private connections between the VPCs.
  peerings = {
    public-apps = { from = "public", to = "apps" }
    apps-dbs    = { from = "apps", to = "dbs" }
    public-dbs  = { from = "public", to = "dbs" } # Used by the VPN only.
  }

  # One route table per tier, and the VPC it belongs to.
  tiers = { web = "public", vpn = "public", app = "apps", db = "dbs" }

  # Who can reach whom. There is no route from web to the databases,
  # and no route from app or db to the internet.
  routes = {
    web-to-internet = { tier = "web", to = "0.0.0.0/0", via = "internet" }
    web-to-apps     = { tier = "web", to = local.vpcs.apps, via = "public-apps" }
    vpn-to-internet = { tier = "vpn", to = "0.0.0.0/0", via = "internet" }
    vpn-to-apps     = { tier = "vpn", to = local.vpcs.apps, via = "public-apps" }
    vpn-to-dbs      = { tier = "vpn", to = local.vpcs.dbs, via = "public-dbs" }
    app-to-public   = { tier = "app", to = local.vpcs.public, via = "public-apps" }
    app-to-dbs      = { tier = "app", to = local.vpcs.dbs, via = "apps-dbs" }
    db-to-apps      = { tier = "db", to = local.vpcs.apps, via = "apps-dbs" }
    db-to-vpn       = { tier = "db", to = local.subnets.vpn-a.cidr, via = "public-dbs" }
  }
}

# ---------- The resources ----------

resource "aws_vpc" "this" {
  for_each = local.vpcs

  cidr_block = each.value
  tags       = { Name = "thmanyah-${each.key}" }
}

resource "aws_subnet" "this" {
  for_each = local.subnets

  vpc_id            = aws_vpc.this[each.value.vpc].id
  cidr_block        = each.value.cidr
  availability_zone = "eu-central-1${each.value.zone}"
  tags              = { Name = "thmanyah-${each.key}" }
}

# The door to the internet. Only the public VPC has one.
resource "aws_internet_gateway" "public" {
  vpc_id = aws_vpc.this["public"].id
  tags   = { Name = "thmanyah-public" }
}

resource "aws_vpc_peering_connection" "this" {
  for_each = local.peerings

  vpc_id      = aws_vpc.this[each.value.from].id
  peer_vpc_id = aws_vpc.this[each.value.to].id
  auto_accept = true
  tags        = { Name = "thmanyah-${each.key}" }
}

resource "aws_route_table" "this" {
  for_each = local.tiers

  vpc_id = aws_vpc.this[each.value].id
  tags   = { Name = "thmanyah-${each.key}" }
}

resource "aws_route_table_association" "this" {
  for_each = local.subnets

  subnet_id      = aws_subnet.this[each.key].id
  route_table_id = aws_route_table.this[each.value.tier].id
}

resource "aws_route" "this" {
  for_each = local.routes

  route_table_id            = aws_route_table.this[each.value.tier].id
  destination_cidr_block    = each.value.to
  gateway_id                = each.value.via == "internet" ? aws_internet_gateway.public.id : null
  vpc_peering_connection_id = each.value.via == "internet" ? null : aws_vpc_peering_connection.this[each.value.via].id
}

# A free private path to S3. The app and database servers have no internet,
# and Amazon Linux keeps its packages in S3.
resource "aws_vpc_endpoint" "s3" {
  for_each = { apps = "app", dbs = "db" }

  vpc_id          = aws_vpc.this[each.key].id
  service_name    = "com.amazonaws.eu-central-1.s3"
  route_table_ids = [aws_route_table.this[each.value].id]
  tags            = { Name = "thmanyah-${each.key}-s3" }
}