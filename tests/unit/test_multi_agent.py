from enterprise_knowledge.agents.multi_agent import (
    build_multi_agent_graph,
)

EU = "eu_ai_act"
NIST = "nist_ai_600_1"

EVIDENCE = [
    {
        "dataset_id": EU,
        "reference_id": "S1",
        "text": "EU evidence",
    },
    {
        "dataset_id": NIST,
        "reference_id": "S2",
        "text": "NIST evidence",
    },
]


def retrieve(question, datasets):
    return [
        item for item in EVIDENCE
        if item["dataset_id"] in datasets
    ]


def generate(question, evidence):
    return [{
        "dataset_id": evidence[0]["dataset_id"],
        "text": "Supported statement",
        "source_ids": [
            evidence[0]["reference_id"]
        ],
    }]


def test_both_agents():
    graph = build_multi_agent_graph(
        retrieve, generate
    )

    result = graph.invoke({
        "question": "Compare both frameworks",
        "source": "both",
    })

    assert result["status"] == "answered"
    assert set(result["agent_results"]) == {
        EU, NIST
    }
    assert len(result["claims"]) == 2


def test_eu_agent_only():
    graph = build_multi_agent_graph(
        retrieve, generate
    )

    result = graph.invoke({
        "question": "Explain Article 9",
        "source": EU,
    })

    assert result["status"] == "answered"
    assert set(result["agent_results"]) == {EU}
    assert "nist_agent" not in result["trace"]


def test_nist_agent_only():
    graph = build_multi_agent_graph(
        retrieve, generate
    )

    result = graph.invoke({
        "question": "Explain NIST",
        "source": NIST,
    })

    assert result["status"] == "answered"
    assert set(result["agent_results"]) == {NIST}


def test_agents_receive_isolated_context():
    observed = []

    def isolated_generate(question, evidence):
        datasets = {
            item["dataset_id"]
            for item in evidence
        }

        assert len(datasets) == 1
        observed.append(datasets)

        return generate(question, evidence)

    graph = build_multi_agent_graph(
        retrieve, isolated_generate
    )

    result = graph.invoke({
        "question": "Compare both",
        "source": "both",
    })

    assert result["status"] == "answered"
    assert observed == [{EU}, {NIST}]


def test_wrong_attribution_rejected():

    def wrong_generate(question, evidence):
        return [{
            "dataset_id": evidence[0]["dataset_id"],
            "text": "Incorrect claim",
            "source_ids": ["S999"],
        }]

    graph = build_multi_agent_graph(
        retrieve, wrong_generate
    )

    result = graph.invoke({
        "question": "Explain Article 9",
        "source": EU,
    })

    assert result["status"] == "abstained"


def test_missing_evidence():

    def forbidden_generate(question, evidence):
        raise AssertionError(
            "Generation should not be called"
        )

    graph = build_multi_agent_graph(
        lambda question, datasets: [],
        forbidden_generate,
    )

    result = graph.invoke({
        "question": "Compare both",
        "source": "both",
    })

    assert result["status"] == "abstained"


def test_latency_monitoring():
    graph = build_multi_agent_graph(
        retrieve, generate
    )

    result = graph.invoke({
        "question": "Compare both",
        "source": "both",
    })

    metrics = result["latency_seconds"]

    assert "retrieval" in metrics
    assert "eu_ai_act_agent" in metrics
    assert "nist_agent" in metrics

    assert all(
        value >= 0
        for value in metrics.values()
    )
