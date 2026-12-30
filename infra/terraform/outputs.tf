output "ecr_repository_urls" {
  description = "Container image repositories"

  value = {
    for name, repo in aws_ecr_repository.service :
    name => repo.repository_url
  }
}

output "execution_role_arns" {
  description = "ECS execution roles"

  value = {
    for name, role in aws_iam_role.execution :
    name => role.arn
  }
}

output "api_task_role_arn" {
  value = aws_iam_role.api_task.arn
}

output "qdrant_secret_arn" {
  description = "Secret identifier, not the secret value"
  value       = aws_secretsmanager_secret.qdrant.arn
}
