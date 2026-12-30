mock_provider "aws" {}

run "services_disabled" {
  command = plan

  assert {
    condition = (
      length(aws_ecs_service.api) == 0 &&
      length(aws_ecs_service.frontend) == 0 &&
      length(aws_lb_listener.https) == 0
    )

    error_message = "Services must be disabled by default."
  }
}

run "unsafe_activation_rejected" {
  command = plan

  variables {
    enable_services = true
  }

  expect_failures = [
    terraform_data.service_guard
  ]
}

run "secured_services_enabled" {
  command = plan

  variables {
    enable_runtime     = true
    enable_services    = true
    runtime_image_tag  = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    runtime_qdrant_url = "https://test.eu-central-1-0.aws.cloud.qdrant.io"

    certificate_arn = "arn:aws:acm:eu-central-1:123456789012:certificate/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

    allowed_client_cidrs = ["192.0.2.10/32"]
  }

  assert {
    condition = (
      length(aws_ecs_service.api) == 1 &&
      length(aws_ecs_service.frontend) == 1
    )

    error_message = "Two ECS services are required."
  }

  assert {
    condition = (
      aws_ecs_service.api[0].desired_count == 1 &&
      aws_ecs_service.frontend[0].desired_count == 1
    )

    error_message = "Unexpected replica count."
  }

  assert {
    condition = (
      aws_lb_listener.https[0].protocol == "HTTPS" &&
      aws_lb_listener.https[0].port == 443
    )

    error_message = "HTTPS is mandatory."
  }

  assert {
    condition = (
      length(aws_vpc_security_group_ingress_rule.https_clients) == 1
    )

    error_message = "Expected IP-restricted ingress."
  }
}
