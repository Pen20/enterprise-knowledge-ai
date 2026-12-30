"""Offline AWS prerequisite assessment tests."""

import json
import sys
from unittest.mock import Mock

import pytest

from scripts import check_aws_readiness as readiness


@pytest.fixture
def services(monkeypatch):

    bedrock = Mock()
    secrets = Mock()
    ecs = Mock()
    ecr = Mock()

    bedrock.get_foundation_model_availability.return_value = {
        "authorizationStatus": "AUTHORIZED",
        "regionAvailability": "AVAILABLE",
    }

    secrets.list_secret_version_ids.return_value = {
        "Versions": [{"VersionStages": ["AWSCURRENT"]}],
    }

    ecs.describe_clusters.return_value = {
        "clusters": [{"status": "ACTIVE"}],
    }

    clients = {
        "bedrock": bedrock,
        "secretsmanager": secrets,
        "ecs": ecs,
        "ecr": ecr,
    }

    session = Mock()
    session.client.side_effect = clients.__getitem__

    monkeypatch.setattr(
        readiness.boto3,
        "Session",
        Mock(return_value=session),
    )

    audit = Mock(return_value={"passed": True})

    monkeypatch.setattr(readiness, "audit_image", audit)

    monkeypatch.setattr(
        sys,
        "argv",
        ["check_aws_readiness", "--tag", "a" * 40],
    )

    return clients, audit


def test_all_prerequisites_ready(services, capsys):

    clients, audit = services

    assert readiness.main() == 0

    result = json.loads(capsys.readouterr().out)

    assert result["aws_prerequisites_ready"] is True
    assert result["status"] == "PASSED"
    assert audit.call_count == 2

    for client in clients.values():
        client.close.assert_called_once()


@pytest.mark.parametrize(
    "authorization,availability",
    [
        ("NOT_AUTHORIZED", "AVAILABLE"),
        ("AUTHORIZED", "NOT_AVAILABLE"),
    ],
)
def test_bedrock_blocked(
    services, capsys, authorization, availability
):

    clients, _ = services

    clients[
        "bedrock"
    ].get_foundation_model_availability.return_value = {
        "authorizationStatus": authorization,
        "regionAvailability": availability,
    }

    assert readiness.main() == 1

    result = json.loads(capsys.readouterr().out)

    assert result["status"] == "BLOCKED"


def test_missing_secret_version(services, capsys):

    clients, _ = services

    clients[
        "secretsmanager"
    ].list_secret_version_ids.return_value = {
        "Versions": []
    }

    assert readiness.main() == 1

    result = json.loads(capsys.readouterr().out)

    assert result["checks"]["qdrant_secret_current_version"] is False


def test_inactive_ecs_cluster(services, capsys):

    clients, _ = services

    clients["ecs"].describe_clusters.return_value = {
        "clusters": [{"status": "INACTIVE"}],
    }

    assert readiness.main() == 1

    result = json.loads(capsys.readouterr().out)

    assert result["checks"]["ecs_cluster_active"] is False


def test_ecr_security_failure(services, capsys):

    _, audit = services

    audit.return_value = {"passed": False}

    assert readiness.main() == 1

    result = json.loads(capsys.readouterr().out)

    assert result["checks"]["ecr_api_security"] is False
    assert result["checks"]["ecr_frontend_security"] is False


def test_clients_closed_on_failure(services):

    clients, _ = services

    clients[
        "bedrock"
    ].get_foundation_model_availability.side_effect = (
        RuntimeError("Simulated AWS failure")
    )

    with pytest.raises(RuntimeError):
        readiness.main()

    for client in clients.values():
        client.close.assert_called_once()
