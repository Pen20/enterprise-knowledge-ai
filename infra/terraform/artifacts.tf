variable "enable_artifact_ci" {
  description = "Enable private artifacts and GitHub OIDC integration"
  type        = bool
  default     = false
}

locals {
  github_repository = "Pen20/enterprise-knowledge-ai"
  github_branch     = "feature/aws-cloud-deployment"

  github_subject = "repo:Pen20@79324087/enterprise-knowledge-ai@1512697183:ref:refs/heads/${local.github_branch}"

  corpus_sha256 = "58389d74fa93dfb75ef364114435a2d5847e4585c31452109bb277aa084eb233"

  corpus_object_key = "corpus/${local.corpus_sha256}/chunks.jsonl"
}

resource "aws_s3_bucket" "artifacts" {
  count = var.enable_artifact_ci ? 1 : 0

  bucket_prefix = "eka-dev-corpus-"
  force_destroy = false
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  count = var.enable_artifact_ci ? 1 : 0

  bucket = aws_s3_bucket.artifacts[0].id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "artifacts" {
  count = var.enable_artifact_ci ? 1 : 0

  bucket = aws_s3_bucket.artifacts[0].id

  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_versioning" "artifacts" {
  count = var.enable_artifact_ci ? 1 : 0

  bucket = aws_s3_bucket.artifacts[0].id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  count = var.enable_artifact_ci ? 1 : 0

  bucket = aws_s3_bucket.artifacts[0].id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_policy" "require_tls" {
  count = var.enable_artifact_ci ? 1 : 0

  bucket = aws_s3_bucket.artifacts[0].id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"

      Resource = [
        aws_s3_bucket.artifacts[0].arn,
        "${aws_s3_bucket.artifacts[0].arn}/*"
      ]

      Condition = {
        Bool = {
          "aws:SecureTransport" = "false"
        }
      }
    }]
  })
}

resource "aws_iam_openid_connect_provider" "github" {
  count = var.enable_artifact_ci ? 1 : 0

  url = "https://token.actions.githubusercontent.com"

  client_id_list = ["sts.amazonaws.com"]
}

resource "aws_iam_role" "github_build" {
  count = var.enable_artifact_ci ? 1 : 0

  name                 = "${local.name}-github-build"
  max_session_duration = 3600

  assume_role_policy = jsonencode({
    Version = "2012-10-17"

    Statement = [{
      Effect = "Allow"

      Principal = {
        Federated = aws_iam_openid_connect_provider.github[0].arn
      }

      Action = "sts:AssumeRoleWithWebIdentity"

      Condition = {
        StringEquals = {
          "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
          "token.actions.githubusercontent.com:sub" = local.github_subject
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "github_build" {
  count = var.enable_artifact_ci ? 1 : 0

  name = "ArtifactReadAndImagePush"
  role = aws_iam_role.github_build[0].id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Sid    = "ReadValidatedCorpus"
        Effect = "Allow"
        Action = ["s3:GetObject"]

        Resource = "${aws_s3_bucket.artifacts[0].arn}/${local.corpus_object_key}"
      },
      {
        Sid      = "ECRAuthentication"
        Effect   = "Allow"
        Action   = ["ecr:GetAuthorizationToken"]
        Resource = "*"
      },
      {
        Sid    = "PushApplicationImages"
        Effect = "Allow"

        Action = [
          "ecr:BatchCheckLayerAvailability",
          "ecr:BatchGetImage",
          "ecr:CompleteLayerUpload",
          "ecr:InitiateLayerUpload",
          "ecr:PutImage",
          "ecr:UploadLayerPart"
        ]

        Resource = [
          for repository in aws_ecr_repository.service :
          repository.arn
        ]
      }
    ]
  })
}

output "artifact_bucket" {
  value = try(aws_s3_bucket.artifacts[0].id, null)
}

output "corpus_object_key" {
  value = local.corpus_object_key
}

output "github_build_role_arn" {
  value = try(aws_iam_role.github_build[0].arn, null)
}
