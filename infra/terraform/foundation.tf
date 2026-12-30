resource "aws_ecr_repository" "service" {
  for_each = local.services

  name                 = "${local.name}/${each.key}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

resource "aws_cloudwatch_log_group" "service" {
  for_each = local.services

  name              = "/ecs/${local.name}/${each.key}"
  retention_in_days = 7
}

resource "aws_secretsmanager_secret" "qdrant" {
  name                    = "${local.name}/qdrant-api-key"
  description             = "Read-only Qdrant API key"
  recovery_window_in_days = 7
}
