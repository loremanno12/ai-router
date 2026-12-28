# Per linux/amd64 e linux/arm64: PC, Raspberry Pi 4 e 5 a 64 bit, server Ampere e Graviton, Mac.
# Le prime due fasi girano sul processore di chi costruisce e l'ultima copia soltanto: l'immagine ARM
# si può preparare anche da un PC, senza emulazione.

FROM --platform=$BUILDPLATFORM node:22-bookworm-slim AS page
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM --platform=$BUILDPLATFORM python:3.12-slim-bookworm AS program
ARG TARGETARCH
WORKDIR /build
COPY requirements.lock ./
RUN case "$TARGETARCH" in \
        amd64) machine=x86_64 ;; \
        arm64) machine=aarch64 ;; \
        *) echo "Processore non supportato ($TARGETARCH): serve un sistema a 64 bit." >&2; exit 1 ;; \
    esac \
    && pip install --no-cache-dir --no-deps --no-compile --only-binary=:all: --target packages \
        --implementation cp --python-version 3.12 \
        --platform "manylinux_2_28_$machine" --platform "manylinux_2_27_$machine" \
        --platform "manylinux_2_17_$machine" --platform "manylinux2014_$machine" \
        -r requirements.lock
# Conversione di modelli, copia per programmi in C e test delle librerie: qui non servono
RUN cd packages && rm -rf bin onnxruntime/transformers onnxruntime/quantization onnxruntime/tools \
        onnxruntime/datasets onnxruntime/capi/libonnxruntime.so* \
    && find . -type d -name tests -prune -exec rm -rf {} +
COPY ai_router/ ./ai_router/
# Il disco del container è di sola lettura: il codice si compila adesso, così l'avvio è più rapido
RUN python -m compileall -q --invalidation-mode unchecked-hash packages ai_router && mkdir data

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 ORT_DISABLE_TELEMETRY=1 \
    SERVER_HOST=0.0.0.0 SERVER_PORT=7860 DATA_DIR=/app/data
WORKDIR /app
COPY --from=program /build/packages/ /usr/local/lib/python3.12/site-packages/
COPY --from=program /build/ai_router/ ./ai_router/
COPY --from=page /build/dist/ ./frontend/dist/
COPY LICENSE ./
COPY --from=program --chown=10001:10001 /build/data/ ./data/
USER 10001:10001
EXPOSE 7860
CMD ["python", "-m", "ai_router.main"]
