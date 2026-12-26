import pytest

from enterprise_knowledge.agents.hybrid_rag import (
    build_graph,
    reciprocal_rank_fusion,
    route_sources,
    select_exact_legal_chunks,
    validate_claims,
)

EU = "eu_ai_act"
NIST = "nist_ai_600_1"

EVIDENCE = [
    {"reference_id": "S1", "dataset_id": EU},
    {"reference_id": "S2", "dataset_id": NIST},
]

CLAIMS = [
    {
        "dataset_id": EU,
        "text": "EU risk management statement.",
        "source_ids": ["S1"],
    },
    {
        "dataset_id": NIST,
        "text": "NIST risk management statement.",
        "source_ids": ["S2"],
    },
]


def test_route_eu():
    assert route_sources("Explain Article 9") == [EU]


def test_route_nist():
    assert route_sources("Explain NIST AI 600-1") == [NIST]


def test_route_both():
    assert route_sources(
        "Compare EU AI Act and NIST"
    ) == [EU, NIST]


def test_rrf():
    result = reciprocal_rank_fusion(
        [["A", "B"], ["B", "C"]]
    )
    assert result[0] == "B"


def test_exact_article():
    documents = [
        {
            "unit_id": "article-9",
            "chunk_id": "A",
            "chunk_index": 0,
        },
        {
            "unit_id": "article-90",
            "chunk_id": "B",
            "chunk_index": 0,
        },
    ]

    result = select_exact_legal_chunks(
        "Explain Article 9",
        documents,
        ["B", "A"],
        4,
    )

    assert result == ["A"]


def test_missing_article():
    with pytest.raises(ValueError):
        select_exact_legal_chunks(
            "Explain Article 999",
            [],
            [],
            4,
        )


def test_valid_citations():
    result = validate_claims(
        CLAIMS, EVIDENCE, [EU, NIST]
    )
    assert result["valid"]


def test_cross_dataset_citation():
    claims = [{
        "dataset_id": NIST,
        "text": "Incorrect attribution.",
        "source_ids": ["S1"],
    }]

    result = validate_claims(
        claims, EVIDENCE, [NIST]
    )

    assert not result["valid"]


def test_missing_dataset_coverage():
    result = validate_claims(
        CLAIMS[:1], EVIDENCE, [EU, NIST]
    )

    assert not result["valid"]


def test_unknown_citation():
    claims = [{
        "dataset_id": EU,
        "text": "Unknown source.",
        "source_ids": ["S999"],
    }]

    assert not validate_claims(
        claims, EVIDENCE, [EU]
    )["valid"]


def test_graph_success():
    graph = build_graph(
        lambda question, datasets: EVIDENCE,
        lambda question, evidence: CLAIMS,
    )

    result = graph.invoke({
        "question": "Compare EU AI Act and NIST",
        "source": "both",
    })

    assert result["status"] == "answered"
    assert result["citation_validation"]["valid"]
    assert result["trace"][-1] == "render"


def test_graph_abstention():
    graph = build_graph(
        lambda question, datasets: EVIDENCE,
        lambda question, evidence: [],
    )

    result = graph.invoke({
        "question": "Compare EU AI Act and NIST",
        "source": "both",
    })

    assert result["status"] == "abstained"


def test_graph_missing_evidence():

    def generate(question, evidence):
        pytest.fail(
            "LLM should not run with missing evidence"
        )

    graph = build_graph(
        lambda question, datasets: [],
        generate,
    )

    result = graph.invoke({
        "question": "Compare EU AI Act and NIST",
        "source": "both",
    })

    assert result["status"] == "abstained"
    assert "generation" not in result["trace"]
