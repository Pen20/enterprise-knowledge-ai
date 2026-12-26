"""Evaluate Enterprise Knowledge AI retrieval capabilities."""

import hashlib
import json
import statistics
import time

from datetime import datetime, timezone
from pathlib import Path

import requests


ROOT = Path(__file__).resolve().parents[1]

API = "http://127.0.0.1:8091/retrieve"

DATASET = (
    ROOT / "data/evaluation/retrieval_benchmark.json"
)

OUTPUT = ROOT / "reports/local/evaluation"


def evaluate_case(case, session):

    start = time.perf_counter()

    expected_status = case.get(
        "expected_status", 200
    )

    expected_units = set(
        case.get("expected_units", [])
    )

    expected_datasets = set(
        case.get("expected_datasets", [])
    )

    positive_case = expected_status == 200

    row = {
        "id": case["id"],
        "question": case["question"],
        "passed": False,
        "hit": False if expected_units else None,
        "reciprocal_rank": (
            0.0 if expected_units else None
        ),
        "source_coverage": (
            False if positive_case else None
        ),
        "source_filtering": (
            False if positive_case else None
        ),
        "exact_reference": (
            False
            if case.get("exact_reference")
            else None
        ),
    }

    try:

        response = session.post(
            API,
            json={
                "question": case["question"],
                "source": case["source"],
            },
            timeout=240,
        )

        row["http_status"] = response.status_code

        if response.status_code != expected_status:

            row["error"] = (
                f"Expected HTTP {expected_status}, "
                f"received {response.status_code}"
            )

        elif not positive_case:

            detail = response.json().get("detail", "")

            row["passed"] = (
                isinstance(detail, str)
                and "Legal reference not found:" in detail
                and "article-999" in detail
            )

        else:

            data = response.json()
            evidence = data["evidence"]

            units = [
                item["unit_id"]
                for item in evidence
            ]

            datasets = {
                item["dataset_id"]
                for item in evidence
            }

            row["retrieved_units"] = units

            row["retrieved_datasets"] = sorted(
                datasets
            )

            row["source_coverage"] = (
                expected_datasets <= datasets
            )

            row["source_filtering"] = (
                bool(evidence)
                and datasets <= expected_datasets
            )

            checks = [
                bool(evidence),
                row["source_coverage"],
                row["source_filtering"],
            ]

            if expected_units:

                ranks = [
                    rank
                    for rank, item in enumerate(
                        evidence, start=1
                    )
                    if item["unit_id"] in expected_units
                    and item["dataset_id"] == "eu_ai_act"
                ]

                row["hit"] = bool(ranks)

                row["reciprocal_rank"] = (
                    1 / ranks[0] if ranks else 0
                )

                checks.append(row["hit"])

            if case.get("exact_reference"):

                row["exact_reference"] = (
                    bool(units)
                    and set(units) == expected_units
                )

                checks.append(
                    row["exact_reference"]
                )

            row["passed"] = all(checks)

    except (
        requests.RequestException,
        ValueError,
        KeyError,
        TypeError,
    ) as exc:

        row["error"] = str(exc)

    row["elapsed_seconds"] = round(
        time.perf_counter() - start, 3
    )

    return row


def average_metric(results, key):

    values = [
        row[key]
        for row in results
        if row[key] is not None
    ]

    return {
        "value": (
            round(statistics.mean(values), 4)
            if values else None
        ),
        "evaluated_cases": len(values),
    }


def main():

    raw = DATASET.read_bytes()
    cases = json.loads(raw)

    if not cases:
        raise ValueError("Empty evaluation dataset")

    results = []

    with requests.Session() as session:

        for case in cases:

            row = evaluate_case(case, session)
            results.append(row)

            status = (
                "PASS" if row["passed"] else "FAIL"
            )

            print(
                f"{case['id']} | {status} | "
                f"{row['elapsed_seconds']}s",
                flush=True,
            )

    successful_requests = [
        row["elapsed_seconds"]
        for row in results
        if row.get("http_status") == 200
    ]

    passed = sum(
        row["passed"] for row in results
    )

    report = {
        "evaluated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "benchmark_sha256": hashlib.sha256(
            raw
        ).hexdigest(),
        "total_cases": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "pass_rate": round(
            passed / len(results), 4
        ),
        "hit_rate": average_metric(
            results, "hit"
        ),
        "mrr": average_metric(
            results, "reciprocal_rank"
        ),
        "source_coverage": average_metric(
            results, "source_coverage"
        ),
        "source_filtering": average_metric(
            results, "source_filtering"
        ),
        "exact_reference_accuracy": average_metric(
            results, "exact_reference"
        ),
        "mean_successful_request_latency_seconds": (
            round(
                statistics.mean(successful_requests),
                3,
            )
            if successful_requests else None
        ),
        "limitations": [
            "Small manually designed smoke benchmark.",
            "NIST passages lack independent relevance labels.",
            "No semantic evaluation of generated answers.",
            "Legal fidelity remains unverified.",
        ],
        "results": results,
    }

    OUTPUT.mkdir(
        parents=True, exist_ok=True
    )

    stamp = datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%S%fZ"
    )

    path = OUTPUT / f"retrieval_{stamp}.json"

    with path.open("x", encoding="utf-8") as handle:

        json.dump(
            report,
            handle,
            indent=2,
            ensure_ascii=False,
        )

    print("\n===== EVALUATION SUMMARY =====")

    print(json.dumps(
        {
            key: value
            for key, value in report.items()
            if key != "results"
        },
        indent=2,
    ))

    print("\nReport:", path)


if __name__ == "__main__":
    main()
