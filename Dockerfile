FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SEWA_ENV=production \
    SEWA_AUTH_MODE=firebase \
    SEWA_STORAGE_MODE=firestore \
    PORT=7860

WORKDIR /app

# Create non-root user for container security
RUN addgroup --system sewa && adduser --system --ingroup sewa sewa

COPY pyproject.toml README.md ./
COPY src ./src
COPY configs ./configs

RUN pip install --no-cache-dir ".[api,ml,firebase]"

USER sewa

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; p=os.environ.get('PORT','7860'); urllib.request.urlopen(f'http://127.0.0.1:{p}/v1/health', timeout=3)"

CMD ["sh", "-c", "uvicorn sewa_finance.api.fastapi_app:get_asgi_app --factory --host 0.0.0.0 --port ${PORT:-7860}"]
