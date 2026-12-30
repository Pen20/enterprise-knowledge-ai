resource "aws_vpc" "main" {
  cidr_block           = "10.42.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = local.name
  }
}

locals {
  subnets = {
    a = {
      cidr = "10.42.1.0/24"
      az   = "${local.region}a"
    }

    b = {
      cidr = "10.42.2.0/24"
      az   = "${local.region}b"
    }
  }
}

resource "aws_subnet" "public" {
  for_each = local.subnets

  vpc_id                  = aws_vpc.main.id
  cidr_block              = each.value.cidr
  availability_zone       = each.value.az
  map_public_ip_on_launch = false

  tags = {
    Name = "${local.name}-public-${each.key}"
  }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id

  tags = {
    Name = "${local.name}-igw"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id
}

resource "aws_route" "internet" {
  route_table_id         = aws_route_table.public.id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.main.id
}

resource "aws_route_table_association" "public" {
  for_each = aws_subnet.public

  subnet_id      = each.value.id
  route_table_id = aws_route_table.public.id
}

resource "aws_security_group" "service" {
  for_each = toset(["alb", "frontend", "api"])

  name        = "${local.name}-${each.key}"
  description = "Security group for ${each.key}"
  vpc_id      = aws_vpc.main.id
}

# ALB -> Streamlit
resource "aws_vpc_security_group_egress_rule" "alb_to_frontend" {
  security_group_id            = aws_security_group.service["alb"].id
  referenced_security_group_id = aws_security_group.service["frontend"].id

  from_port   = 8501
  to_port     = 8501
  ip_protocol = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "frontend_from_alb" {
  security_group_id            = aws_security_group.service["frontend"].id
  referenced_security_group_id = aws_security_group.service["alb"].id

  from_port   = 8501
  to_port     = 8501
  ip_protocol = "tcp"
}

# Streamlit -> FastAPI
resource "aws_vpc_security_group_egress_rule" "frontend_to_api" {
  security_group_id            = aws_security_group.service["frontend"].id
  referenced_security_group_id = aws_security_group.service["api"].id

  from_port   = 8091
  to_port     = 8091
  ip_protocol = "tcp"
}

resource "aws_vpc_security_group_ingress_rule" "api_from_frontend" {
  security_group_id            = aws_security_group.service["api"].id
  referenced_security_group_id = aws_security_group.service["frontend"].id

  from_port   = 8091
  to_port     = 8091
  ip_protocol = "tcp"
}

# HTTPS outbound access: ECR, CloudWatch,
# Secrets Manager, Bedrock and Qdrant.
resource "aws_vpc_security_group_egress_rule" "https" {
  for_each = local.services

  security_group_id = aws_security_group.service[each.key].id
  cidr_ipv4         = "0.0.0.0/0"
  from_port         = 443
  to_port           = 443
  ip_protocol       = "tcp"
}
