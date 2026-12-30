terraform {
  required_version = ">= 1.7.0, < 2.0.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region = local.region

  default_tags {
    tags = {
      Project     = "EnterpriseKnowledgeAI"
      Environment = "dev"
      ManagedBy   = "Terraform"
    }
  }
}

data "aws_caller_identity" "current" {}

locals {
  region   = "eu-central-1"
  name     = "enterprise-knowledge-ai-dev"
  services = toset(["api", "frontend"])

  bedrock_models = [
    "openai.gpt-oss-20b-1:0",
    "amazon.titan-embed-text-v2:0"
  ]
}
