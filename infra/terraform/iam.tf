locals {
  ecs_trust_policy = jsonencode({
    Version = "2012-10-17"

    Statement = [{
      Effect = "Allow"

      Principal = {
        Service = "ecs-tasks.amazonaws.com"
      }

      Action = "sts:AssumeRole"

      Condition = {
        StringEquals = {
          "aws:SourceAccount" = data.aws_caller_identity.current.account_id
        }

        ArnLike = {
          "aws:SourceArn" = "arn:aws:ecs:${local.region}:${data.aws_caller_identity.current.account_id}:*"
        }
      }
    }]
  })
}

resource "aws_iam_role" "execution" {
  for_each = local.services

  name               = "${local.name}-${each.key}-execution"
  assume_role_policy = local.ecs_trust_policy
}

resource "aws_iam_role_policy" "execution" {
  for_each = local.services

  name = "container-execution"
  role = aws_iam_role.execution[each.key].id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = concat(
      [
        {
          Effect   = "Allow"
          Action   = ["ecr:GetAuthorizationToken"]
          Resource = ["*"]
        },
        {
          Effect = "Allow"

          Action = [
            "ecr:BatchCheckLayerAvailability",
            "ecr:GetDownloadUrlForLayer",
            "ecr:BatchGetImage"
          ]

          Resource = [
            aws_ecr_repository.service[each.key].arn
          ]
        },
        {
          Effect = "Allow"

          Action = [
            "logs:CreateLogStream",
            "logs:PutLogEvents"
          ]

          Resource = [
            "${aws_cloudwatch_log_group.service[each.key].arn}:log-stream:*"
          ]
        }
      ],
      each.key == "api" ? [
        {
          Effect = "Allow"

          Action = [
            "secretsmanager:GetSecretValue"
          ]

          Resource = [
            aws_secretsmanager_secret.qdrant.arn
          ]
        }
      ] : []
    )
  })
}

resource "aws_iam_role" "api_task" {
  name               = "${local.name}-api-task"
  assume_role_policy = local.ecs_trust_policy
}

resource "aws_iam_role_policy" "api_bedrock" {
  name = "bedrock-inference"
  role = aws_iam_role.api_task.id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [{
      Effect = "Allow"
      Action = ["bedrock:InvokeModel"]

      Resource = [
        for model in local.bedrock_models :
        "arn:aws:bedrock:${local.region}::foundation-model/${model}"
      ]
    }]
  })
}
