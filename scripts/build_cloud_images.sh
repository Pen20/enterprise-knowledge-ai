#!/usr/bin/env bash

set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

cd "$ROOT"

CORPUS="${1:?Provide the chunks.jsonl path}"
TAG="${2:-cloud-test}"

EXPECTED_SHA="58389d74fa93dfb75ef364114435a2d5847e4585c31452109bb277aa084eb233"

ACTUAL_SHA="$(sha256sum "$CORPUS" | cut -d ' ' -f 1)"

if [[ "$ACTUAL_SHA" != "$EXPECTED_SHA" ]]; then
    echo "STOP: Corpus SHA256 mismatch"
    exit 1
fi

CONTEXT="$(mktemp -d)"
trap 'rm -rf -- "$CONTEXT"' EXIT

cp Dockerfile.cloud requirements.cloud-api.txt requirements.cloud-frontend.txt "$CONTEXT/"

while IFS= read -r -d '' file; do

    case "$file" in
        *.py)
            test -f "$file"
            test ! -L "$file"

            mkdir -p "$CONTEXT/$(dirname "$file")"
            cp "$file" "$CONTEXT/$file"
            ;;
    esac

done < <(git ls-files -z -- src/ apps/)

cp "$CORPUS" "$CONTEXT/chunks.jsonl"

mkdir -p "$CONTEXT/.streamlit"

python - \
    "$ROOT/.streamlit/config.toml" \
    "$CONTEXT/.streamlit/config.toml" <<'PY'
import json
import sys
import tomllib

from pathlib import Path

source = Path(sys.argv[1])
destination = Path(sys.argv[2])

config = tomllib.loads(
    source.read_text(encoding="utf-8")
)

lines = ["[theme]"]

for key, value in config.get("theme", {}).items():

    if not isinstance(value, (str, bool, int, float)):
        raise ValueError(f"Unsupported theme setting: {key}")

    lines.append(
        f"{json.dumps(key)} = {json.dumps(value)}"
    )

destination.write_text(
    "\n".join(lines) + "\n",
    encoding="utf-8",
)
PY

echo "CORPUS INTEGRITY: PASSED"

docker build \
    --platform linux/amd64 \
    --target api \
    -f "$CONTEXT/Dockerfile.cloud" \
    -t "enterprise-knowledge-api:$TAG" \
    "$CONTEXT"

docker build \
    --platform linux/amd64 \
    --target frontend \
    -f "$CONTEXT/Dockerfile.cloud" \
    -t "enterprise-knowledge-frontend:$TAG" \
    "$CONTEXT"

echo "CLOUD IMAGES: BUILT"
