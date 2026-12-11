FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SEWA_ENV=development \
    SEWA_AUTH_MODE=dev

WORKDIR /app

# Create non-root user for container security
RUN addgroup --system sewa && adduser --system --ingroup sewa sewa

COPY pyproject.toml README.md ./
COPY src ./src
COPY configs ./configs

RUN pip install --no-cache-dir ".[api,ml]"

USER sewa

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/v1/health', timeout=3)"

CMD ["uvicorn", "sewa_finance.api.fastapi_app:get_asgi_app", "--factory", "--host", "0.0.0.0", "--port", "8080"]
