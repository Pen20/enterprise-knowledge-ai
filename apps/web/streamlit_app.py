"""Enterprise Knowledge AI — Streamlit frontend."""

import json
import os

from urllib.parse import urlparse

import requests
import streamlit as st


API_URL = os.getenv(
    "KNOWLEDGE_API_URL",
    "http://127.0.0.1:8091",
).rstrip("/")

SOURCE_LABELS = {
    "Automatic selection": "auto",
    "EU AI Act": "eu_ai_act",
    "NIST AI 600-1": "nist_ai_600_1",
    "Both knowledge sources": "both",
}

OPERATIONS = {
    "Document retrieval": "retrieve",
    "Hybrid RAG": "hybrid",
    "Supervised Multi-Agent": "multi_agent",
}

DATASET_LABELS = {
    "eu_ai_act": "EU AI Act",
    "nist_ai_600_1": "NIST AI 600-1",
}


st.set_page_config(
    page_title="Enterprise Knowledge AI",
    page_icon="🛡️",
    layout="wide",
)

if "latest_result" not in st.session_state:
    st.session_state.latest_result = None

if "last_error" not in st.session_state:
    st.session_state.last_error = None


def check_backend():
    try:
        response = requests.get(
            f"{API_URL}/health",
            timeout=3,
        )
        response.raise_for_status()
        return response.json()

    except (requests.RequestException, ValueError):
        return None


def call_backend(question, source, operation):

    payload = {
        "question": question,
        "source": source,
    }

    if operation == "retrieve":
        endpoint = "/retrieve"
        timeout = 240

    else:
        endpoint = "/ask"
        payload["mode"] = operation
        timeout = 1300

    response = requests.post(
        f"{API_URL}{endpoint}",
        json=payload,
        timeout=timeout,
    )

    response.raise_for_status()
    return response.json()


def valid_source_url(url):
    parsed = urlparse(url)

    return (
        parsed.scheme == "https"
        and parsed.hostname in {
            "doi.org",
            "nist.gov",
            "nvlpubs.nist.gov",
            "ai-act-service-desk.ec.europa.eu",
            "eur-lex.europa.eu",
        }
        and parsed.username is None
        and parsed.password is None
    )


def render_evidence(evidence):

    st.subheader("Retrieved evidence")

    if not evidence:
        st.info("No evidence returned.")
        return

    for item in evidence:

        label = DATASET_LABELS.get(
            item["dataset_id"],
            item["dataset_id"],
        )

        heading = (
            f"[{item['reference_id']}] "
            f"{item['title']}"
        )

        with st.expander(heading):

            st.caption(
                f"{label} · {item['unit_id']}"
            )

            st.text(item["text"])

            st.caption(
                "Verification: "
                + item["verification_status"]
            )

            st.code(
                item["chunk_id"],
                language=None,
            )

            if valid_source_url(item["source_url"]):
                st.link_button(
                    "Open official source",
                    item["source_url"],
                )


def render_monitoring(result):

    st.subheader("Execution monitoring")

    if result.get("trace"):
        st.code(
            " → ".join(result["trace"]),
            language=None,
        )

    timings = result.get(
        "latency_seconds", {}
    )

    if timings:
        st.table([
            {
                "Component": component,
                "Seconds": elapsed,
            }
            for component, elapsed in timings.items()
        ])

    validation = result.get(
        "citation_validation", {}
    )

    if validation:

        if validation.get("valid"):
            st.success(
                "Citation structure and dataset "
                "coverage checks passed."
            )
        else:
            st.warning(
                "Citation validation requires review."
            )

        st.json(validation)

    agents = result.get(
        "agent_results", {}
    )

    for dataset, agent in agents.items():
        with st.expander(
            DATASET_LABELS.get(dataset, dataset)
            + " — Agent diagnostics"
        ):
            st.json(agent)

    st.caption(
        "Request ID: " + result["request_id"]
    )


with st.sidebar:

    st.header("Enterprise Knowledge AI")

    st.caption(
        "AI governance and risk management"
    )

    health = check_backend()

    if health is None:
        st.error("Backend unavailable")

    elif health.get("busy"):
        st.warning("Backend busy")

    else:
        st.success("Backend connected")

    st.divider()

    st.subheader("Knowledge base")

    st.markdown(
        "- EU AI Act\n"
        "- NIST AI 600-1"
    )

    st.divider()

    st.subheader("Technology")

    st.markdown(
        "- LangGraph\n"
        "- Qdrant\n"
        "- BM25 + RRF\n"
        "- Ollama / Qwen 2.5 3B\n"
        "- FastAPI"
    )

    st.divider()

    st.caption(
        "Local research prototype. "
        "Not a legally verified compliance service."
    )


st.title("AI Governance Assistant")

st.markdown(
    "Explore AI governance and risk management "
    "with source-grounded retrieval and "
    "supervised AI agents."
)

with st.form("knowledge_query"):

    question = st.text_area(
        "Your question",
        value=(
            "What are the requirements of Article 9?"
        ),
        height=120,
        max_chars=1000,
        key="question",
    )

    left, right = st.columns(2)

    with left:
        source_label = st.selectbox(
            "Knowledge source",
            list(SOURCE_LABELS),
            key="source",
        )

    with right:
        operation_label = st.selectbox(
            "Execution mode",
            list(OPERATIONS),
            key="operation",
        )

    st.caption(
        "Document retrieval does not call the "
        "generative model. AI answer modes may "
        "take several minutes on CPU."
    )

    submitted = st.form_submit_button(
        "Run analysis",
        type="primary",
        use_container_width=True,
    )


if submitted:

    st.session_state.latest_result = None
    st.session_state.last_error = None

    if not question.strip():

        st.session_state.last_error = (
            "Please enter a question."
        )

    else:

        try:
            with st.spinner(
                "Processing your request..."
            ):

                result = call_backend(
                    question.strip(),
                    SOURCE_LABELS[source_label],
                    OPERATIONS[operation_label],
                )

            st.session_state.latest_result = {
                "question": question.strip(),
                "operation": operation_label,
                "source": source_label,
                "result": result,
            }

        except requests.Timeout:

            st.session_state.last_error = (
                "The local AI request timed out."
            )

        except requests.HTTPError as exc:

            code = (
                exc.response.status_code
                if exc.response is not None
                else "unknown"
            )

            st.session_state.last_error = (
                f"Backend returned HTTP {code}. "
                "Check the API terminal and retry."
            )

        except requests.RequestException:

            st.session_state.last_error = (
                "Unable to connect to the backend."
            )

        except ValueError:

            st.session_state.last_error = (
                "Backend returned an invalid response."
            )


if st.session_state.last_error:
    st.error(st.session_state.last_error)


stored = st.session_state.latest_result

if stored:

    result = stored["result"]

    st.divider()

    st.caption(
        f"{stored['operation']} · "
        f"{stored['source']}"
    )

    st.text(stored["question"])

    evidence = result.get("evidence", [])

    a, b, c = st.columns(3)

    a.metric(
        "Retrieved passages",
        len(evidence),
    )

    b.metric(
        "Source datasets",
        len(result.get("datasets", [])),
    )

    c.metric(
        "Execution time",
        f"{result['elapsed_seconds']:.2f} s",
    )

    answer_tab, evidence_tab, monitoring_tab = (
        st.tabs([
            "Result",
            "Source evidence",
            "Monitoring",
        ])
    )

    with answer_tab:

        if result.get("status") == "abstained":

            st.warning(
                "The system abstained. "
                "Human review is required."
            )

            st.text(result["answer"])

        elif "answer" in result:

            st.subheader("Generated answer")
            st.text(result["answer"])

        else:

            st.success(
                "Document retrieval completed. "
                "Open Source evidence to inspect "
                "the retrieved passages."
            )

        for warning in result.get("warnings", []):
            st.warning(warning)

        if (
            "answer" not in result
            and "eu_ai_act" in result.get("datasets", [])
        ):
            st.warning(
                "Independent EU legal fidelity "
                "verification is pending."
            )

    with evidence_tab:
        render_evidence(evidence)

    with monitoring_tab:
        render_monitoring(result)

    st.download_button(
        "Export result as JSON",
        data=json.dumps(
            stored,
            indent=2,
            ensure_ascii=False,
        ),
        file_name="enterprise_knowledge_result.json",
        mime="application/json",
    )

else:

    st.info(
        "Choose a knowledge source and execution "
        "mode, then run an analysis."
    )
