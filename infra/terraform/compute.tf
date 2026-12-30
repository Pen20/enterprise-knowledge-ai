resource "aws_ecs_cluster" "main" {
  name = local.name
}

resource "aws_service_discovery_private_dns_namespace" "main" {
  count = local.services_enabled ? 1 : 0

  name        = "eka.internal"
  description = "Private service discovery for Enterprise Knowledge AI"
  vpc         = aws_vpc.main.id
}

resource "aws_service_discovery_service" "api" {
  count = local.services_enabled ? 1 : 0

  name = "api"

  dns_config {
    namespace_id = aws_service_discovery_private_dns_namespace.main[0].id

    dns_records {
      ttl  = 10
      type = "A"
    }

    routing_policy = "MULTIVALUE"
  }
}

resource "aws_lb" "main" {
  count = local.services_enabled ? 1 : 0

  name               = "eka-dev-alb"
  internal           = false
  load_balancer_type = "application"

  subnets = [
    for subnet in aws_subnet.public : subnet.id
  ]

  security_groups = [
    aws_security_group.service["alb"].id
  ]

  idle_timeout               = 300
  enable_deletion_protection = false
}

resource "aws_lb_target_group" "frontend" {
  count = local.services_enabled ? 1 : 0

  name        = "eka-dev-frontend"
  port        = 8501
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = aws_vpc.main.id

  health_check {
    enabled             = true
    path                = "/_stcore/health"
    protocol            = "HTTP"
    matcher             = "200"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }
}

output "internal_api_url" {
  value = local.services_enabled ? "http://api.eka.internal:8091" : null
}

output "load_balancer_dns" {
  value = try(aws_lb.main[0].dns_name, null)
}
