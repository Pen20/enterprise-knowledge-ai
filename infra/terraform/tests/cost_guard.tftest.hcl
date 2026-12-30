mock_provider "aws" {}

run "artifact_bootstrap_without_runtime" {
  command = plan

  variables {
    enable_artifact_ci = true
  }

  assert {
    condition = (
      length(aws_s3_bucket.artifacts) == 1 &&
      length(aws_iam_role.github_build) == 1
    )

    error_message = "Artifact infrastructure must be available."
  }

  assert {
    condition = (
      length(aws_lb.main) == 0 &&
      length(aws_lb_target_group.frontend) == 0 &&
      length(aws_service_discovery_private_dns_namespace.main) == 0 &&
      length(aws_service_discovery_service.api) == 0 &&
      length(aws_ecs_service.api) == 0 &&
      length(aws_ecs_service.frontend) == 0
    )

    error_message = "Runtime infrastructure must not start during artifact bootstrap."
  }
}

run "runtime_infrastructure_enabled" {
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
      length(aws_lb.main) == 1 &&
      length(aws_lb_target_group.frontend) == 1 &&
      length(aws_service_discovery_private_dns_namespace.main) == 1 &&
      length(aws_service_discovery_service.api) == 1
    )

    error_message = "Runtime networking must be available when enabled."
  }

  assert {
    condition = (
      aws_lb_target_group.frontend[0].port == 8501 &&
      aws_lb_target_group.frontend[0].target_type == "ip"
    )

    error_message = "Invalid Fargate target configuration."
  }

  assert {
    condition = (
      aws_service_discovery_private_dns_namespace.main[0].name == "eka.internal"
    )

    error_message = "Unexpected service discovery namespace."
  }
}
