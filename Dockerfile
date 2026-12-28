FROM node:22-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2
WORKDIR /app
# ONNX Runtime usa la libreria OpenMP di sistema; Node non entra nell'immagine finale.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 router && useradd --uid 10001 --gid router --no-create-home router
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY ai_router/ ./ai_router/
COPY LICENSE ./
COPY --from=frontend /build/dist/ ./frontend/dist/
RUN install -d -m 0750 -o router -g router /app/data
USER 10001:10001
ENV SERVER_HOST=0.0.0.0 SERVER_PORT=7860 DATA_DIR=/app/data ORT_DISABLE_TELEMETRY=1
EXPOSE 7860
CMD ["python", "-m", "ai_router.main"]
