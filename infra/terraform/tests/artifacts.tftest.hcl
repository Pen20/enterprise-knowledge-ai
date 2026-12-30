mock_provider "aws" {}

run "artifacts_disabled" {
  command = plan

  assert {
    condition = (
      length(aws_s3_bucket.artifacts) == 0 &&
      length(aws_iam_role.github_build) == 0 &&
      length(aws_iam_openid_connect_provider.github) == 0
    )

    error_message = "Artifact resources must be disabled by default."
  }
}

run "secure_artifacts_enabled" {
  command = plan

  variables {
    enable_artifact_ci = true
  }

  assert {
    condition = (
      aws_s3_bucket_public_access_block.artifacts[0].block_public_acls &&
      aws_s3_bucket_public_access_block.artifacts[0].block_public_policy &&
      aws_s3_bucket_public_access_block.artifacts[0].ignore_public_acls &&
      aws_s3_bucket_public_access_block.artifacts[0].restrict_public_buckets
    )

    error_message = "Public S3 access must be blocked."
  }

  assert {
    condition = (
      aws_s3_bucket_versioning.artifacts[0].versioning_configuration[0].status == "Enabled"
    )

    error_message = "Artifact versioning must be enabled."
  }

  assert {
    condition     = !aws_s3_bucket.artifacts[0].force_destroy
    error_message = "Nonempty corpus buckets must not be force deleted."
  }

  assert {
    condition = (
      local.github_subject ==
      "repo:Pen20@79324087/enterprise-knowledge-ai@1512697183:ref:refs/heads/feature/aws-cloud-deployment"
    )

    error_message = "GitHub trust must be restricted to the intended branch."
  }

  assert {
    condition = (
      aws_iam_role.github_build[0].max_session_duration == 3600
    )

    error_message = "Unexpected IAM session duration."
  }

  assert {
    condition = (
      aws_iam_openid_connect_provider.github[0].url ==
      "https://token.actions.githubusercontent.com"
    )

    error_message = "Unexpected OIDC identity provider."
  }
}
