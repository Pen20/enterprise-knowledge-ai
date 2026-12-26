FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/src:/app

WORKDIR /app

COPY requirements.runtime.txt .

RUN python -m pip install \
    --no-cache-dir \
    -r requirements.runtime.txt

COPY src/ ./src/
COPY apps/ ./apps/

RUN useradd --create-home appuser

USER appuser

EXPOSE 8091 8501

CMD ["python", "-m", "uvicorn", "apps.api.main:app", "--host", "127.0.0.1", "--port", "8091", "--workers", "1"]
