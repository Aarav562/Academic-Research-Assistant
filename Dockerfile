# The whole app in one image: the API, which also serves the built frontend.
FROM node:24-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 ARA_DATA_DIR=/data HF_HOME=/models
# Only a proxy on a private network may tell the app the visitor's address, which limits failed logins.
ENV FORWARDED_ALLOW_IPS=127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,100.64.0.0/10,fc00::/7

COPY requirements.txt constraints.txt ./
# The extra index has the CPU build of PyTorch. The default one for Linux brings several GB of GPU libraries.
RUN pip install -r requirements.txt -c constraints.txt --extra-index-url https://download.pytorch.org/whl/cpu

# The reranker and the speech model are part of the image, so a start doesn't depend on a download.
ARG RERANK_MODEL=BAAI/bge-reranker-base
ARG WHISPER_MODEL=base
ENV WHISPER_MODEL=$WHISPER_MODEL
RUN python -c "from sentence_transformers import CrossEncoder; CrossEncoder('$RERANK_MODEL')" \
 && python -c "from faster_whisper.utils import download_model; download_model('$WHISPER_MODEL')"

COPY . .
COPY --from=frontend /frontend/dist frontend/dist

RUN useradd --create-home ara && mkdir -p /data && chown ara /data && chmod -R a+rX /models
USER ara
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/api/health')"

# One process only: indexing and answering run in its background threads.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
