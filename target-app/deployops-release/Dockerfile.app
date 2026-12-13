# syntax=docker/dockerfile:1
FROM python:3.12.8-slim-bookworm AS builder
WORKDIR /install
COPY requirements-api.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements-api.txt

FROM python:3.12.8-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MODEL_PATH=/app/artifacts/model.joblib
WORKDIR /app
COPY --from=builder /install /usr/local
COPY app.py features.py ./
RUN groupadd --system app && useradd --system --gid app --home-dir /app app \
    && mkdir -p /app/artifacts && chown -R app:app /app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)" || exit 1
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
