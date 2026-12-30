mock_provider "aws" {}

run "runtime_disabled" {
  command = plan

  assert {
    condition     = length(aws_ecs_task_definition.service) == 0
    error_message = "Runtime must be disabled by default."
  }
}

run "runtime_enabled" {
  command = plan

  variables {
    enable_runtime     = true
    runtime_image_tag  = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    runtime_qdrant_url = "https://test.eu-central-1-0.aws.cloud.qdrant.io"
  }

  assert {
    condition     = length(aws_ecs_task_definition.service) == 2
    error_message = "Two ECS task definitions are required."
  }

  assert {
    condition = (
      aws_ecs_task_definition.service["api"].cpu == "1024" &&
      aws_ecs_task_definition.service["api"].memory == "2048"
    )

    error_message = "Unexpected API resource allocation."
  }

  assert {
    condition = (
      aws_ecs_task_definition.service["frontend"].cpu == "512" &&
      aws_ecs_task_definition.service["frontend"].memory == "1024"
    )

    error_message = "Unexpected frontend resource allocation."
  }

  assert {
    condition = alltrue([
      for task in aws_ecs_task_definition.service :
      task.network_mode == "awsvpc"
    ])

    error_message = "Unexpected ECS networking configuration."
  }
}
