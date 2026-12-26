"""Supervised multi-agent RAG for AI governance."""

import argparse
import json
import time

from typing import TypedDict
from langgraph.graph import END, START, StateGraph

from enterprise_knowledge.agents.hybrid_rag import (
    AgentState,
    DATASETS,
    LABELS,
    HybridRetriever,
    generate_claims,
    print_evidence,
    route_sources,
    validate_claims,
)

EU = "eu_ai_act"
NIST = "nist_ai_600_1"


class MultiAgentState(AgentState, total=False):
    agent_results: dict
    latency_seconds: dict


def build_multi_agent_graph(retrieve_fn, generate_fn):

    def supervisor(state):
        datasets = route_sources(
            state["question"],
            state.get("source", "auto"),
        )

        return {
            "datasets": datasets,
            "claims": [],
            "agent_results": {},
            "latency_seconds": {},
            "trace": ["supervisor"],
        }

    def retrieve(state):
        start = time.perf_counter()

        evidence = retrieve_fn(
            state["question"],
            state["datasets"],
        )

        return {
            "evidence": evidence,
            "latency_seconds": {
                **state["latency_seconds"],
                "retrieval": round(
                    time.perf_counter() - start, 3
                ),
            },
            "trace": state["trace"] + [
                "hybrid_retrieval"
            ],
        }

    def specialist(state, dataset, name):
        start = time.perf_counter()

        evidence = [
            item
            for item in state["evidence"]
            if item["dataset_id"] == dataset
        ]

        if evidence:
            claims = generate_fn(
                state["question"], evidence
            )
        else:
            claims = []

        validation = validate_claims(
            claims,
            evidence,
            [dataset],
        )

        status = (
            "answered"
            if validation["valid"]
            else "abstained"
        )

        elapsed = round(
            time.perf_counter() - start, 3
        )

        return {
            "claims": state["claims"] + (
                claims if validation["valid"] else []
            ),
            "agent_results": {
                **state["agent_results"],
                dataset: {
                    "agent": name,
                    "status": status,
                    "validation": validation,
                    "claim_count": (
                        len(claims)
                        if validation["valid"]
                        else 0
                    ),
                },
            },
            "latency_seconds": {
                **state["latency_seconds"],
                name: elapsed,
            },
            "trace": state["trace"] + [name],
        }

    def eu_agent(state):
        return specialist(
            state, EU, "eu_ai_act_agent"
        )

    def nist_agent(state):
        return specialist(
            state, NIST, "nist_agent"
        )

    def validate(state):
        result = validate_claims(
            state["claims"],
            state["evidence"],
            state["datasets"],
        )

        return {
            "citation_validation": result,
            "trace": state["trace"] + [
                "citation_validator"
            ],
        }

    def synthesize(state):
        sections = []

        for dataset in state["datasets"]:
            lines = [LABELS[dataset]]

            for claim in state["claims"]:
                if claim["dataset_id"] != dataset:
                    continue

                citations = " ".join(
                    f"[{ref}]"
                    for ref in claim["source_ids"]
                )

                lines.append(
                    f"- {claim['text']} {citations}"
                )

            sections.append("\n".join(lines))

        return {
            "answer": "\n\n".join(sections),
            "status": "answered",
            "trace": state["trace"] + [
                "response_synthesizer"
            ],
        }

    def abstain(state):
        return {
            "answer": (
                "Unable to provide a sufficiently "
                "supported response. Human review required."
            ),
            "status": "abstained",
            "trace": state["trace"] + [
                "human_review_required"
            ],
        }

    def after_retrieval(state):
        covered = {
            item["dataset_id"]
            for item in state["evidence"]
        }

        if covered != set(state["datasets"]):
            return "abstain"

        if EU in state["datasets"]:
            return "eu_agent"

        return "nist_agent"

    def after_eu(state):
        result = state["agent_results"][EU]

        if result["status"] != "answered":
            return "validate"

        if NIST in state["datasets"]:
            return "nist_agent"

        return "validate"

    def after_validation(state):
        if state["citation_validation"]["valid"]:
            return "synthesize"

        return "abstain"

    graph = StateGraph(MultiAgentState)

    graph.add_node("supervisor", supervisor)
    graph.add_node("retrieve", retrieve)
    graph.add_node("eu_agent", eu_agent)
    graph.add_node("nist_agent", nist_agent)
    graph.add_node("validate", validate)
    graph.add_node("synthesize", synthesize)
    graph.add_node("abstain", abstain)

    graph.add_edge(START, "supervisor")
    graph.add_edge("supervisor", "retrieve")

    graph.add_conditional_edges(
        "retrieve",
        after_retrieval,
        {
            "eu_agent": "eu_agent",
            "nist_agent": "nist_agent",
            "abstain": "abstain",
        },
    )

    graph.add_conditional_edges(
        "eu_agent",
        after_eu,
        {
            "nist_agent": "nist_agent",
            "validate": "validate",
        },
    )

    graph.add_edge("nist_agent", "validate")

    graph.add_conditional_edges(
        "validate",
        after_validation,
        {
            "synthesize": "synthesize",
            "abstain": "abstain",
        },
    )

    graph.add_edge("synthesize", END)
    graph.add_edge("abstain", END)

    return graph.compile()


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("question")

    parser.add_argument(
        "--source",
        choices=["auto", "both", *DATASETS],
        default="auto",
    )

    args = parser.parse_args()
    start = time.perf_counter()

    retriever = HybridRetriever()

    graph = build_multi_agent_graph(
        retriever.search,
        generate_claims,
    )

    print(
        "Executing supervised agents...",
        flush=True,
    )

    result = graph.invoke({
        "question": args.question,
        "source": args.source,
    })

    print("\n===== MULTI-AGENT TRACE =====")
    print(" -> ".join(result["trace"]))

    print("\n===== AGENT RESULTS =====")
    print(json.dumps(
        result["agent_results"],
        indent=2,
    ))

    print("\n===== ANSWER =====")
    print(result["answer"])

    print_evidence(result["evidence"])

    print("\n===== CITATION VALIDATION =====")
    print(json.dumps(
        result.get("citation_validation", {}),
        indent=2,
    ))

    print("\n===== LATENCY PER COMPONENT =====")
    print(json.dumps(
        result["latency_seconds"],
        indent=2,
    ))

    print("Status:", result["status"])

    if EU in result["datasets"]:
        print(
            "WARNING: EU legal fidelity has not "
            "been independently verified."
        )

    print(
        "Total elapsed seconds:",
        round(time.perf_counter() - start, 2),
    )


if __name__ == "__main__":
    main()
