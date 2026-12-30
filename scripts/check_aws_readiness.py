"""Read-only AWS runtime prerequisite assessment."""

import argparse
import json

import boto3

from scripts.audit_ecr_images import audit_image


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument("--profile", default=None)
    parser.add_argument("--region", default="eu-central-1")
    parser.add_argument("--tag", required=True)

    args = parser.parse_args()

    session = boto3.Session(
        profile_name=args.profile,
        region_name=args.region,
    )

    checks = {}

    with_clients = [
        session.client("bedrock"),
        session.client("secretsmanager"),
        session.client("ecs"),
        session.client("ecr"),
    ]

    bedrock, secrets, ecs, ecr = with_clients

    try:

        for model in [
            "openai.gpt-oss-20b-1:0",
            "amazon.titan-embed-text-v2:0",
        ]:

            response = bedrock.get_foundation_model_availability(
                modelId=model,
            )

            checks[model] = (
                response["authorizationStatus"] == "AUTHORIZED"
                and response["regionAvailability"] == "AVAILABLE"
            )

        versions = secrets.list_secret_version_ids(
            SecretId="enterprise-knowledge-ai-dev/qdrant-api-key",
        )

        checks["qdrant_secret_current_version"] = any(
            "AWSCURRENT" in item.get("VersionStages", [])
            for item in versions.get("Versions", [])
        )

        clusters = ecs.describe_clusters(
            clusters=["enterprise-knowledge-ai-dev"],
        )

        checks["ecs_cluster_active"] = any(
            cluster["status"] == "ACTIVE"
            for cluster in clusters.get("clusters", [])
        )

        for service in ["api", "frontend"]:

            report = audit_image(
                ecr,
                f"enterprise-knowledge-ai-dev/{service}",
                args.tag,
            )

            checks[f"ecr_{service}_security"] = report["passed"]

    finally:

        for client in with_clients:
            client.close()

    passed = all(checks.values())

    print(json.dumps({
        "checks": checks,
        "aws_prerequisites_ready": passed,
        "status": "PASSED" if passed else "BLOCKED",
    }, indent=2))

    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
