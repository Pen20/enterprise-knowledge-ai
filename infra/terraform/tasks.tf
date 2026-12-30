variable "enable_runtime" {
  description = "Enable application task definitions"
  type        = bool
  default     = false
}

variable "runtime_image_tag" {
  description = "Immutable Git commit SHA used as image tag"
  type        = string
  default     = ""

  validation {
    condition = (
      var.runtime_image_tag == "" ||
      can(regex("^[0-9a-f]{40}$", var.runtime_image_tag))
    )

    error_message = "Use a full Git commit SHA."
  }
}

variable "runtime_qdrant_url" {
  description = "Qdrant Cloud HTTPS endpoint"
  type        = string
  default     = ""

  validation {
    condition = (
      var.runtime_qdrant_url == "" ||
      can(regex(
        "^https://[a-z0-9-]+\\.eu-central-1-0\\.aws\\.cloud\\.qdrant\\.io$",
        var.runtime_qdrant_url
      ))
    )

    error_message = "Use the Frankfurt Qdrant Cloud HTTPS endpoint."
  }
}

locals {
  task_settings = {
    api = {
      cpu    = "1024"
      memory = "2048"
      port   = 8091
      health = "/health"
    }

    frontend = {
      cpu    = "512"
      memory = "1024"
      port   = 8501
      health = "/_stcore/health"
    }
  }

  frontend_api_env_name = "KNOWLEDGE_API_URL"
}

resource "aws_ecs_task_definition" "service" {
  for_each = var.enable_runtime ? local.task_settings : {}

  family                   = "${local.name}-${each.key}"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]

  cpu    = each.value.cpu
  memory = each.value.memory

  execution_role_arn = aws_iam_role.execution[each.key].arn

  task_role_arn = (
    each.key == "api" ?
    aws_iam_role.api_task.arn : null
  )

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  container_definitions = jsonencode([{
    name      = each.key
    image     = "${aws_ecr_repository.service[each.key].repository_url}:${var.runtime_image_tag}"
    essential = true
    user      = "65532:65532"

    portMappings = [{
      containerPort = each.value.port
      protocol      = "tcp"
    }]

    environment = each.key == "api" ? [
      {
        name  = "EKA_GENERATION_PROVIDER"
        value = "bedrock"
      },
      {
        name  = "EKA_EMBEDDING_PROVIDER"
        value = "bedrock"
      },
      {
        name  = "EKA_AWS_REGION"
        value = local.region
      },
      {
        name  = "EKA_BEDROCK_LLM_MODEL"
        value = local.bedrock_models[0]
      },
      {
        name  = "EKA_QDRANT_URL"
        value = var.runtime_qdrant_url
      },
      {
        name  = "EKA_QDRANT_COLLECTION"
        value = "enterprise_knowledge_titan_v1"
      },
      {
        name  = "EKA_CHUNKS_PATH"
        value = "/app/corpus/chunks.jsonl"
      }
      ] : [
      {
        name  = local.frontend_api_env_name
        value = "http://api.eka.internal:8091"
      }
    ]

    secrets = each.key == "api" ? [
      {
        name      = "EKA_QDRANT_API_KEY"
        valueFrom = aws_secretsmanager_secret.qdrant.arn
      }
    ] : []

    healthCheck = {
      command = [
        "CMD",
        "python",
        "-c",
        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${each.value.port}${each.value.health}', timeout=5)"
      ]

      interval    = 30
      timeout     = 10
      retries     = 3
      startPeriod = 60
    }

    logConfiguration = {
      logDriver = "awslogs"

      options = {
        awslogs-group         = aws_cloudwatch_log_group.service[each.key].name
        awslogs-region        = local.region
        awslogs-stream-prefix = each.key
      }
    }
  }])

  lifecycle {
    precondition {
      condition = (
        var.runtime_image_tag != "" &&
        var.runtime_qdrant_url != ""
      )

      error_message = "Runtime image tag and Qdrant URL are required."
    }
  }
}
