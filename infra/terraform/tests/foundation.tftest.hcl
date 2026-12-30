mock_provider "aws" {}

run "validate_foundation" {
  command = plan

  assert {
    condition     = length(aws_ecr_repository.service) == 2
    error_message = "Two ECR repositories are required."
  }

  assert {
    condition = alltrue([
      for repo in aws_ecr_repository.service :
      repo.image_tag_mutability == "IMMUTABLE"
    ])

    error_message = "ECR image tags must be immutable."
  }

  assert {
    condition = alltrue([
      for group in aws_cloudwatch_log_group.service :
      group.retention_in_days == 7
    ])

    error_message = "Log retention must be seven days."
  }

  assert {
    condition = length(
      aws_iam_role.execution
    ) == 2

    error_message = "Separate execution roles are required."
  }

  assert {
    condition = toset(
      jsondecode(
        aws_iam_role_policy.api_bedrock.policy
      ).Statement[0].Action
    ) == toset(["bedrock:InvokeModel"])

    error_message = "Bedrock permissions are too broad."
  }

  assert {
    condition = length(
      jsondecode(
        aws_iam_role_policy.api_bedrock.policy
      ).Statement[0].Resource
    ) == 2

    error_message = "Only two Bedrock models are expected."
  }
}
