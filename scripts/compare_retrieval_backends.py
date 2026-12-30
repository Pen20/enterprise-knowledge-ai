"""Compare local and cloud Qdrant retrieval backends."""

import argparse
import getpass
import hashlib
import json
import os
import socket
import statistics
import subprocess
import sys
import time

from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests

import evaluate_retrieval as evaluator


ROOT = Path(__file__).resolve().parents[1]
COLLECTION = "enterprise_knowledge_nomic_v1"


class TrackingSession(requests.Session):

    def __init__(self):
        super().__init__()
        self.trust_env = False
        self.last_ids = None

    def post(self, url, **kwargs):

        self.last_ids = None

        response = super().post(url, **kwargs)

        if response.status_code == 200:

            evidence = response.json()["evidence"]

            self.last_ids = []

            for row in evidence:

                identity = row.get("chunk_id")

                if not identity:

                    content = json.dumps(
                        [
                            row["dataset_id"],
                            row["unit_id"],
                            row["text"],
                        ],
                        ensure_ascii=False,
                    )

                    identity = hashlib.sha256(
                        content.encode("utf-8")
                    ).hexdigest()

                self.last_ids.append(identity)

        return response


def check_port(port):

    with socket.socket() as sock:

        try:
            sock.bind(("127.0.0.1", port))

        except OSError as exc:
            raise RuntimeError(
                f"Port {port} is not available"
            ) from exc


@contextmanager
def backend(port, env):

    with requests.Session() as session:

        session.trust_env = False

        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "apps.api.main:app",
                "--host", "127.0.0.1",
                "--port", str(port),
                "--workers", "1",
                "--log-level", "warning",
            ],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        url = f"http://127.0.0.1:{port}"

        try:

            deadline = time.monotonic() + 60

            while time.monotonic() < deadline:

                if process.poll() is not None:

                    raise RuntimeError(
                        f"Backend on port {port} failed to start"
                    )

                try:

                    response = session.get(
                        url + "/health",
                        timeout=2,
                    )

                    if response.status_code == 200:
                        break

                except requests.RequestException:
                    pass

                time.sleep(0.5)

            else:
                raise RuntimeError(
                    f"Backend on port {port} is not ready"
                )

            yield url + "/retrieve"

        finally:

            if process.poll() is None:

                process.terminate()

                try:
                    process.wait(timeout=10)

                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def summarize(rows):

    successful = [
        row["elapsed_seconds"]
        for row in rows
        if row.get("http_status") == 200
        and row["passed"]
    ]

    return {
        "executions": len(rows),
        "passed": sum(row["passed"] for row in rows),
        "pass_rate": round(
            sum(row["passed"] for row in rows) / len(rows),
            4,
        ),
        "hit_rate": evaluator.average_metric(rows, "hit"),
        "mrr": evaluator.average_metric(
            rows, "reciprocal_rank"
        ),
        "source_coverage": evaluator.average_metric(
            rows, "source_coverage"
        ),
        "source_filtering": evaluator.average_metric(
            rows, "source_filtering"
        ),
        "exact_reference_accuracy": evaluator.average_metric(
            rows, "exact_reference"
        ),
        "mean_latency_seconds": (
            round(statistics.mean(successful), 4)
            if successful else None
        ),
        "median_latency_seconds": (
            round(statistics.median(successful), 4)
            if successful else None
        ),
    }


def run_case(case, url, session):

    evaluator.API = url

    row = evaluator.evaluate_case(case, session)

    row["retrieved_ids"] = session.last_ids

    return row


def compare_ids(local, cloud):

    a = local["retrieved_ids"]
    b = cloud["retrieved_ids"]

    if not a or not b:
        return None

    if not local["passed"] or not cloud["passed"]:
        return None

    union = set(a) | set(b)

    return {
        "ordered_match": a == b,
        "set_match": set(a) == set(b),
        "jaccard": len(set(a) & set(b)) / len(union),
    }


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--chunks",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--repeats",
        type=int,
        default=3,
    )

    args = parser.parse_args()

    if args.repeats < 1:
        raise ValueError("Repeats must be at least one")

    chunks = args.chunks.resolve()

    if not chunks.is_file():
        raise FileNotFoundError(chunks)

    cloud_url = input(
        "Qdrant HTTPS Endpoint: "
    ).strip().rstrip("/")

    parsed = urlsplit(cloud_url)

    if not (
        parsed.scheme == "https"
        and parsed.hostname
        and parsed.hostname.endswith(".aws.cloud.qdrant.io")
        and parsed.username is None
        and parsed.password is None
        and not parsed.path
        and not parsed.query
        and not parsed.fragment
    ):
        raise ValueError("Invalid Qdrant Cloud endpoint")

    key = getpass.getpass(
        "Qdrant Read-only API Key: "
    ).strip()

    if not key:
        raise ValueError("Missing API key")

    raw = evaluator.DATASET.read_bytes()
    cases = json.loads(raw)

    base = os.environ.copy()

    base.pop("EKA_QDRANT_API_KEY", None)

    base.update({
        "PYTHONPATH": f"{ROOT / 'src'}:{ROOT}",
        "EKA_CHUNKS_PATH": str(chunks),
        "EKA_OLLAMA_URL": "http://localhost:11434",
        "EKA_EMBED_MODEL": "nomic-embed-text",
        "EKA_LLM_MODEL": "qwen2.5:3b",
        "EKA_QDRANT_COLLECTION": COLLECTION,
    })

    local_env = {
        **base,
        "EKA_QDRANT_URL": "http://localhost:6333",
    }

    cloud_env = {
        **base,
        "EKA_QDRANT_URL": cloud_url,
        "EKA_QDRANT_API_KEY": key,
    }

    check_port(18091)
    check_port(18092)

    results = {"local": [], "cloud": []}
    pairs = []

    with (
        backend(18091, local_env) as local_api,
        backend(18092, cloud_env) as cloud_api,
        TrackingSession() as session,
    ):

        urls = {
            "local": local_api,
            "cloud": cloud_api,
        }

        print("===== WARMUP =====")

        for mode, url in urls.items():

            row = run_case(cases[0], url, session)

            if not row["passed"]:

                raise RuntimeError(
                    f"{mode} warmup failed: "
                    f"{row.get('error', 'Benchmark check failed')}"
                )

        for repeat in range(args.repeats):

            for index, case in enumerate(cases):

                pair = {}

                order = (
                    ["local", "cloud"]
                    if (repeat + index) % 2 == 0
                    else ["cloud", "local"]
                )

                for mode in order:

                    row = run_case(
                        case,
                        urls[mode],
                        session,
                    )

                    row["repeat"] = repeat + 1

                    results[mode].append(row)
                    pair[mode] = row

                    status = (
                        "PASS" if row["passed"] else "FAIL"
                    )

                    print(
                        f"R{repeat + 1} | "
                        f"{case['id']} | {mode} | "
                        f"{status} | "
                        f"{row['elapsed_seconds']}s",
                        flush=True,
                    )

                agreement = compare_ids(
                    pair["local"],
                    pair["cloud"],
                )

                pairs.append({
                    "id": case["id"],
                    "repeat": repeat + 1,
                    "agreement": agreement,
                })

    valid_pairs = [
        row["agreement"]
        for row in pairs
        if row["agreement"] is not None
    ]

    report = {
        "evaluated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "benchmark_sha256": hashlib.sha256(raw).hexdigest(),
        "unique_cases": len(cases),
        "repetitions": args.repeats,
        "local": summarize(results["local"]),
        "cloud": summarize(results["cloud"]),
        "agreement": {
            "evaluated_pairs": len(valid_pairs),
            "ordered_match_rate": (
                statistics.mean(
                    p["ordered_match"] for p in valid_pairs
                )
                if valid_pairs else None
            ),
            "set_match_rate": (
                statistics.mean(
                    p["set_match"] for p in valid_pairs
                )
                if valid_pairs else None
            ),
            "mean_jaccard": (
                statistics.mean(
                    p["jaccard"] for p in valid_pairs
                )
                if valid_pairs else None
            ),
        },
        "results": results,
        "pairs": pairs,
        "limitations": [
            "Small manually designed benchmark",
            "Latency includes local embedding inference",
            "Both APIs execute locally",
            "Repeated executions are not independent queries",
            "Agreement is not a semantic relevance measure",
        ],
    }

    output_dir = ROOT / "reports/local/evaluation"
    output_dir.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%S%fZ"
    )

    output = output_dir / f"local_vs_cloud_{stamp}.json"

    with output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)

    summary = {
        key: value
        for key, value in report.items()
        if key not in {"results", "pairs"}
    }

    print("\n===== COMPARATIVE EVALUATION =====")
    print(json.dumps(summary, indent=2))

    print("\nReport:", output)


if __name__ == "__main__":
    main()
