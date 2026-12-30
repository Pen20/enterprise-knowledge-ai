"""Offline tests for Qdrant payload index management."""

import pytest

from scripts import migrate_qdrant_cloud as migration


REQUIRED = {
    "dataset_id": {"data_type": "keyword"},
    "embedding_model_digest": {"data_type": "keyword"},
}


@pytest.fixture
def index_api(monkeypatch):

    state = {
        "schema": {},
        "writes": [],
        "completed": True,
        "persist": True,
    }

    def fake_api(session, url, method, path, **kwargs):

        if method == "GET":
            return {
                "payload_schema": dict(state["schema"])
            }

        assert method == "PUT"
        assert path.endswith("/index")
        assert kwargs["params"] == {"wait": "true"}

        payload = kwargs["json"]
        field = payload["field_name"]

        assert payload["field_schema"] == "keyword"

        state["writes"].append(field)

        if state["completed"] and state["persist"]:
            state["schema"][field] = {
                "data_type": "keyword"
            }

        return {
            "status": (
                "completed"
                if state["completed"]
                else "acknowledged"
            )
        }

    monkeypatch.setattr(migration, "api", fake_api)

    return state


def test_create_missing_indexes(index_api):

    migration.ensure_payload_indexes(
        None,
        "https://example.com",
    )

    assert index_api["schema"] == REQUIRED
    assert len(index_api["writes"]) == 2


def test_existing_indexes_are_preserved(index_api):

    index_api["schema"] = dict(REQUIRED)

    migration.ensure_payload_indexes(
        None,
        "https://example.com",
    )

    assert index_api["writes"] == []


def test_incompatible_index_rejected(index_api):

    index_api["schema"] = {
        "embedding_model_digest": {
            "data_type": "integer"
        }
    }

    with pytest.raises(
        RuntimeError,
        match="Incompatible index type",
    ):

        migration.ensure_payload_indexes(
            None,
            "https://example.com",
        )

    assert index_api["writes"] == []


def test_unconfirmed_creation_rejected(index_api):

    index_api["completed"] = False

    with pytest.raises(
        RuntimeError,
        match="Index creation not confirmed",
    ):

        migration.ensure_payload_indexes(
            None,
            "https://example.com",
        )


def test_missing_index_after_creation(index_api):

    index_api["persist"] = False

    with pytest.raises(
        RuntimeError,
        match="Missing required index",
    ):

        migration.ensure_payload_indexes(
            None,
            "https://example.com",
        )
