variable "enable_services" {
  description = "Enable running Fargate services"
  type        = bool
  default     = false
}

variable "certificate_arn" {
  description = "ACM certificate ARN in eu-central-1"
  type        = string
  default     = ""

  validation {
    condition = (
      var.certificate_arn == "" ||
      can(regex(
        "^arn:aws:acm:eu-central-1:[0-9]{12}:certificate/[a-f0-9-]+$",
        var.certificate_arn
      ))
    )

    error_message = "Use a Frankfurt ACM certificate ARN."
  }
}

variable "allowed_client_cidrs" {
  description = "IPv4 addresses allowed to access the development frontend"
  type        = set(string)
  default     = []

  validation {
    condition = alltrue([
      for cidr in var.allowed_client_cidrs :
      can(cidrnetmask(cidr)) && endswith(cidr, "/32")
    ])

    error_message = "Use individual IPv4 addresses with /32."
  }
}

locals {
  services_enabled = var.enable_runtime && var.enable_services
}

resource "terraform_data" "service_guard" {
  lifecycle {
    precondition {
      condition = !var.enable_services || (
        var.enable_runtime &&
        var.certificate_arn != "" &&
        length(var.allowed_client_cidrs) > 0
      )

      error_message = "Runtime, HTTPS certificate and source IP restrictions must be configured before starting services."
    }
  }
}

resource "aws_vpc_security_group_ingress_rule" "https_clients" {
  for_each = local.services_enabled ? var.allowed_client_cidrs : toset([])

  security_group_id = aws_security_group.service["alb"].id
  cidr_ipv4         = each.value
  from_port         = 443
  to_port           = 443
  ip_protocol       = "tcp"
}

resource "aws_lb_listener" "https" {
  count = local.services_enabled ? 1 : 0

  load_balancer_arn = aws_lb.main[0].arn

  port            = 443
  protocol        = "HTTPS"
  ssl_policy      = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn = var.certificate_arn

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.frontend[0].arn
  }

  depends_on = [terraform_data.service_guard]
}

resource "aws_ecs_service" "api" {
  count = local.services_enabled ? 1 : 0

  name            = "${local.name}-api"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.service["api"].arn

  desired_count    = 1
  launch_type      = "FARGATE"
  platform_version = "1.4.0"

  enable_execute_command  = false
  enable_ecs_managed_tags = true
  wait_for_steady_state   = true

  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  network_configuration {
    subnets = [
      for subnet in aws_subnet.public : subnet.id
    ]

    security_groups = [
      aws_security_group.service["api"].id
    ]

    assign_public_ip = true
  }

  service_registries {
    registry_arn = aws_service_discovery_service.api[0].arn
  }

  depends_on = [
    terraform_data.service_guard,
    aws_iam_role_policy.execution,
    aws_iam_role_policy.api_bedrock,
    aws_route.internet,
    aws_route_table_association.public
  ]
}

resource "aws_ecs_service" "frontend" {
  count = local.services_enabled ? 1 : 0

  name            = "${local.name}-frontend"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.service["frontend"].arn

  desired_count    = 1
  launch_type      = "FARGATE"
  platform_version = "1.4.0"

  enable_execute_command  = false
  enable_ecs_managed_tags = true
  wait_for_steady_state   = true

  health_check_grace_period_seconds = 60

  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  network_configuration {
    subnets = [
      for subnet in aws_subnet.public : subnet.id
    ]

    security_groups = [
      aws_security_group.service["frontend"].id
    ]

    assign_public_ip = true
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.frontend[0].arn
    container_name   = "frontend"
    container_port   = 8501
  }

  depends_on = [
    aws_lb_listener.https,
    aws_ecs_service.api,
    aws_iam_role_policy.execution
  ]
}
