mock_provider "aws" {}

run "validate_network" {
  command = plan

  assert {
    condition     = aws_vpc.main.cidr_block == "10.42.0.0/16"
    error_message = "Unexpected VPC address range."
  }

  assert {
    condition     = length(aws_subnet.public) == 2
    error_message = "Two public subnets are required."
  }

  assert {
    condition = length(toset([
      for subnet in aws_subnet.public :
      subnet.availability_zone
    ])) == 2

    error_message = "Subnets must use different availability zones."
  }

  assert {
    condition     = length(aws_security_group.service) == 3
    error_message = "Three security groups are required."
  }

  assert {
    condition = (
      aws_vpc_security_group_ingress_rule.api_from_frontend.from_port == 8091 &&
      aws_vpc_security_group_ingress_rule.api_from_frontend.to_port == 8091
    )

    error_message = "Unexpected backend ingress port."
  }

  assert {
    condition = (
      length(aws_lb.main) == 0 &&
      length(aws_lb_target_group.frontend) == 0
    )

    error_message = "Load balancing must remain disabled by default."
  }

  assert {
    condition = (
      length(aws_service_discovery_private_dns_namespace.main) == 0 &&
      length(aws_service_discovery_service.api) == 0
    )

    error_message = "Service discovery must remain disabled by default."
  }

  assert {
    condition     = aws_ecs_cluster.main.name == "enterprise-knowledge-ai-dev"
    error_message = "Unexpected ECS cluster name."
  }
}
