"""Offline tests for the ECR security gate."""

import json
from unittest.mock import Mock

import pytest

from scripts.audit_ecr_images import (
    audit_image,
    executable_digest,
)


def make_image():

    return {
        "imageId": {"imageDigest": "sha256:index"},
        "imageManifest": json.dumps({
            "manifests": [
                {
                    "digest": "sha256:executable",
                    "platform": {
                        "os": "linux",
                        "architecture": "amd64",
                    },
                },
                {
                    "digest": "sha256:attestation",
                    "platform": {
                        "os": "unknown",
                        "architecture": "unknown",
                    },
                },
            ],
        }),
    }


def test_executable_manifest_selection():

    assert executable_digest(make_image()) == "sha256:executable"


def test_missing_executable_manifest():

    image = {"imageManifest": '{"manifests": []}'}

    with pytest.raises(ValueError):
        executable_digest(image)


@pytest.mark.parametrize(
    "status,counts,expected",
    [
        ("COMPLETE", {}, True),
        ("COMPLETE", {"MEDIUM": 1}, True),
        ("COMPLETE", {"CRITICAL": 1}, False),
        ("COMPLETE", {"HIGH": 1}, False),
        ("IN_PROGRESS", {}, False),
        ("FAILED", {}, False),
    ],
)
def test_security_gate(status, counts, expected):

    client = Mock()

    client.batch_get_image.return_value = {
        "images": [make_image()],
    }

    client.describe_image_scan_findings.return_value = {
        "imageScanStatus": {"status": status},
        "imageScanFindings": {
            "findingSeverityCounts": counts,
        },
    }

    result = audit_image(client, "test-repository", "a" * 40)

    assert result["passed"] is expected

    client.describe_image_scan_findings.assert_called_once_with(
        repositoryName="test-repository",
        imageId={"imageDigest": "sha256:executable"},
    )


def test_missing_findings_rejected():

    client = Mock()

    client.batch_get_image.return_value = {
        "images": [make_image()],
    }

    client.describe_image_scan_findings.return_value = {
        "imageScanStatus": {"status": "COMPLETE"},
    }

    result = audit_image(client, "test-repository", "a" * 40)

    assert result["passed"] is False
