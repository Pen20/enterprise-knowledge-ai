#!/usr/bin/env bash

set -euo pipefail

TAG="${1:?Provide image tag}"

SUFFIX="$$-$RANDOM"
NET="eka-smoke-$SUFFIX"
API="eka-api-$SUFFIX"
WEB="eka-web-$SUFFIX"

cleanup() {
    docker rm -f "$WEB" "$API" >/dev/null 2>&1 || true
    docker network rm "$NET" >/dev/null 2>&1 || true
}

trap cleanup EXIT

docker network create --internal "$NET"

docker run -d \
    --name "$API" \
    --network "$NET" \
    --network-alias api \
    -e EKA_GENERATION_PROVIDER=ollama \
    -e EKA_EMBEDDING_PROVIDER=ollama \
    "enterprise-knowledge-api:$TAG"

docker run -d \
    --name "$WEB" \
    --network "$NET" \
    -e KNOWLEDGE_API_URL=http://api:8091 \
    "enterprise-knowledge-frontend:$TAG"

READY=false

for i in $(seq 1 30)
do
    if docker exec "$WEB" python -c '
import urllib.request

for url in [
    "http://api:8091/health",
    "http://127.0.0.1:8501/_stcore/health",
]:
    with urllib.request.urlopen(url, timeout=3) as response:
        assert response.status == 200
' 2>/dev/null
    then
        READY=true
        break
    fi

    sleep 2
done

if [ "$READY" != true ]; then
    docker logs --tail 50 "$API"
    docker logs --tail 50 "$WEB"
    exit 1
fi

echo "SERVICE HEALTH CHECKS: PASSED"

docker exec "$API" python -c '
import hashlib
import importlib.util
import os

from pathlib import Path
from enterprise_knowledge.agents.hybrid_rag import HybridRetriever

assert os.getuid() == 65532
assert os.getgid() == 65532

data = Path("/app/corpus/chunks.jsonl").read_bytes()

assert hashlib.sha256(data).hexdigest() == "58389d74fa93dfb75ef364114435a2d5847e4585c31452109bb277aa084eb233"
assert len(data.splitlines()) == 684

assert importlib.util.find_spec("PIL") is None
assert importlib.util.find_spec("streamlit") is None

retriever = HybridRetriever()

print("API CORPUS AND DEPENDENCY ISOLATION: PASSED")
'

docker exec "$WEB" python -c '
import importlib.util
import os

from pathlib import Path

assert os.getuid() == 65532
assert os.getgid() == 65532

assert not Path("/app/corpus/chunks.jsonl").exists()
assert importlib.util.find_spec("boto3") is None
assert importlib.util.find_spec("langgraph") is None

print("FRONTEND ISOLATION: PASSED")
'

echo "CLOUD CONTAINER INTEGRATION: PASSED"
