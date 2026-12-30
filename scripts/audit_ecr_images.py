"""Read-only ECR security gate for cloud application images."""

import argparse
import json
import re
from datetime import datetime, timezone

import boto3


def executable_digest(image):

    manifest = json.loads(image["imageManifest"])

    candidates = [
        item["digest"]
        for item in manifest["manifests"]
        if item.get("platform", {}).get("os") == "linux"
        and item.get("platform", {}).get("architecture") == "amd64"
    ]

    if len(candidates) != 1:
        raise ValueError("Expected exactly one linux/amd64 image")

    return candidates[0]


def audit_image(client, repository, tag):

    response = client.batch_get_image(
        repositoryName=repository,
        imageIds=[{"imageTag": tag}],
    )

    if len(response.get("images", [])) != 1:
        raise RuntimeError(f"Image not found: {repository}")

    image = response["images"][0]
    digest = executable_digest(image)

    scan = client.describe_image_scan_findings(
        repositoryName=repository,
        imageId={"imageDigest": digest},
    )

    status = scan["imageScanStatus"]["status"]

    counts = scan.get("imageScanFindings", {}).get(
        "findingSeverityCounts", {}
    )

    passed = (
        status == "COMPLETE"
        and "imageScanFindings" in scan
        and counts.get("CRITICAL", 0) == 0
        and counts.get("HIGH", 0) == 0
    )

    return {
        "repository": repository,
        "tag": tag,
        "index_digest": image["imageId"]["imageDigest"],
        "executable_digest": digest,
        "scan_status": status,
        "severity_counts": counts,
        "passed": passed,
    }


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument("--tag", required=True)
    parser.add_argument("--profile", default=None)
    parser.add_argument("--region", default="eu-central-1")

    args = parser.parse_args()

    if not re.fullmatch(r"[a-f0-9]{40}", args.tag):
        parser.error("Expected a complete Git commit SHA")

    session = boto3.Session(
        profile_name=args.profile,
        region_name=args.region,
    )

    client = session.client("ecr")

    try:

        reports = [
            audit_image(
                client,
                f"enterprise-knowledge-ai-dev/{service}",
                args.tag,
            )
            for service in ["api", "frontend"]
        ]

        passed = all(row["passed"] for row in reports)

        print(json.dumps({
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
            "images": reports,
            "passed": passed,
            "scope": "ECR OS package vulnerability scan",
        }, indent=2))

    finally:
        client.close()

    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
