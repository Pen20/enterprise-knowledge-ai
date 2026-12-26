"""REST API for Enterprise Knowledge AI."""

import logging
import time

from threading import Lock
from typing import Literal
from uuid import uuid4

import requests

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator

from enterprise_knowledge.agents.hybrid_rag import (
    HybridRetriever,
    build_graph,
    generate_claims,
    route_sources,
)

from enterprise_knowledge.agents.multi_agent import (
    build_multi_agent_graph,
)


logger = logging.getLogger(__name__)

Source = Literal[
    "auto",
    "both",
    "eu_ai_act",
    "nist_ai_600_1",
]

Mode = Literal["hybrid", "multi_agent"]


class RetrievalRequest(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=1000,
    )
    source: Source = "auto"

    @field_validator("question")
    @classmethod
    def validate_question(cls, value):
        value = value.strip()

        if not value:
            raise ValueError("Question cannot be empty")

        return value


class AskRequest(RetrievalRequest):
    mode: Mode = "hybrid"


class Evidence(BaseModel):
    reference_id: str
    dataset_id: str
    chunk_id: str
    unit_id: str
    title: str
    source_url: str
    verification_status: str
    text: str


class RetrievalResponse(BaseModel):
    request_id: str
    datasets: list[str]
    evidence: list[Evidence]
    elapsed_seconds: float


class AskResponse(BaseModel):
    request_id: str
    mode: Mode
    status: Literal["answered", "abstained"]
    answer: str
    datasets: list[str]
    evidence: list[Evidence]
    trace: list[str]
    citation_validation: dict
    agent_results: dict
    latency_seconds: dict
    elapsed_seconds: float
    warnings: list[str]


class KnowledgeEngine:

    def __init__(self):
        self.retriever = HybridRetriever()

        self.graphs = {
            "hybrid": build_graph(
                self.retriever.search,
                generate_claims,
            ),
            "multi_agent": build_multi_agent_graph(
                self.retriever.search,
                generate_claims,
            ),
        }

    def retrieve(self, question, source):
        datasets = route_sources(
            question, source
        )

        evidence = self.retriever.search(
            question, datasets
        )

        return {
            "datasets": datasets,
            "evidence": evidence,
        }

    def ask(self, question, source, mode):
        return self.graphs[mode].invoke({
            "question": question,
            "source": source,
        })


def create_app(engine_factory=KnowledgeEngine):

    app = FastAPI(
        title="Enterprise Knowledge AI",
        version="0.1.0",
        description=(
            "Hybrid and supervised multi-agent RAG "
            "for AI governance and risk management."
        ),
    )

    operation_lock = Lock()
    app.state.operation_lock = operation_lock

    engine = None

    def execute(operation):
        nonlocal engine

        request_id = str(uuid4())
        start = time.perf_counter()

        if not operation_lock.acquire(blocking=False):
            raise HTTPException(
                status_code=503,
                detail="Engine busy. Please retry later.",
                headers={"Retry-After": "10"},
            )

        try:
            if engine is None:
                engine = engine_factory()

            result = operation(engine)

            elapsed = round(
                time.perf_counter() - start, 3
            )

            logger.info(
                "request_id=%s elapsed_seconds=%s",
                request_id,
                elapsed,
            )

            return {
                **result,
                "request_id": request_id,
                "elapsed_seconds": elapsed,
            }

        except requests.Timeout as exc:
            raise HTTPException(
                status_code=504,
                detail="Local AI service timed out.",
            ) from exc

        except (
            requests.RequestException,
            FileNotFoundError,
        ) as exc:
            raise HTTPException(
                status_code=503,
                detail="Required service or corpus unavailable.",
            ) from exc

        except ValueError as exc:
            if str(exc).startswith(
                "Legal reference not found:"
            ):
                raise HTTPException(
                    status_code=422,
                    detail=str(exc),
                ) from exc

            logger.exception(
                "Engine validation error: %s",
                request_id,
            )

            raise HTTPException(
                status_code=500,
                detail="Engine validation error.",
            ) from exc

        except Exception as exc:
            logger.exception(
                "Request failed: %s",
                request_id,
            )

            raise HTTPException(
                status_code=500,
                detail="Internal engine error.",
            ) from exc

        finally:
            operation_lock.release()

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "service": "enterprise-knowledge-ai",
            "version": "0.1.0",
            "engine_initialized": engine is not None,
            "busy": operation_lock.locked(),
        }

    @app.post(
        "/retrieve",
        response_model=RetrievalResponse,
    )
    def retrieve(payload: RetrievalRequest):

        return execute(
            lambda knowledge: knowledge.retrieve(
                payload.question,
                payload.source,
            )
        )

    @app.post(
        "/ask",
        response_model=AskResponse,
    )
    def ask(payload: AskRequest):

        result = execute(
            lambda knowledge: knowledge.ask(
                payload.question,
                payload.source,
                payload.mode,
            )
        )

        warnings = []

        if "eu_ai_act" in result["datasets"]:
            warnings.append(
                "EU legal fidelity has not been "
                "independently verified."
            )

        warnings.append(
            "Citation checks do not guarantee "
            "semantic or legal correctness."
        )

        return {
            "request_id": result["request_id"],
            "mode": payload.mode,
            "status": result["status"],
            "answer": result["answer"],
            "datasets": result["datasets"],
            "evidence": result["evidence"],
            "trace": result["trace"],
            "citation_validation": result.get(
                "citation_validation", {}
            ),
            "agent_results": result.get(
                "agent_results", {}
            ),
            "latency_seconds": result.get(
                "latency_seconds", {}
            ),
            "elapsed_seconds": result["elapsed_seconds"],
            "warnings": warnings,
        }

    return app


app = create_app()
