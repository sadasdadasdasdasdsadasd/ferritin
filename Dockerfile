FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FERRITIN_DATA=/data

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --system ferritin \
    && useradd --system --gid ferritin --home-dir /app ferritin \
    && mkdir -p /data \
    && chown ferritin:ferritin /data

COPY *.py schema.json ./
COPY assets/ ./assets/
COPY corpus/ ./corpus/
COPY docs/ ./docs/
COPY examples/ ./examples/
COPY tests/ ./tests/

USER ferritin
EXPOSE 8765
CMD ["python", "-c", "import app, uvicorn; app.load(); uvicorn.run(app.app, host='0.0.0.0', port=8765, log_level='warning')"]
