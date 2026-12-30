# v6 (K45): Qwen3-4B, GGUF biçiminde, llama.cpp ile çalışır.
# v7 (K46): aynı imaj, LoRA ile eğitilmiş GGUF --build-arg ile verilir (GGUF_DEPO, GGUF, MODEL_ADI).
# Aşama 1: llama-cpp-python kaynak koddan derlenir (derleyici yalnızca bu aşamada gerekir).
FROM python:3.12-slim AS derleme
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip wheel --no-cache-dir -w /tekerler -r requirements.txt

# Aşama 2: çalışma imajı. Derleyici ve kaynak kodlar burada yok; yalnızca hazır paketler.
FROM python:3.12-slim

ARG GGUF_DEPO=Qwen/Qwen3-4B-GGUF
ARG GGUF=Qwen3-4B-Q4_K_M.gguf
ARG MODEL_ADI=Qwen/Qwen3-4B-Q4_K_M
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MODEL_DOSYASI=/modeller/${GGUF} \
    MODEL_ADI=${MODEL_ADI}

# libgomp1: llama.cpp'nin çok çekirdekli hesaplama kütüphanesi (OpenMP)
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 uygulama

WORKDIR /app
COPY --from=derleme /tekerler /tekerler
RUN pip install /tekerler/*.whl && rm -rf /tekerler

# Model imajın içine indirilir; konteyner açılırken internete ihtiyaç duymaz. Lisans: Apache-2.0 (Qwen3)
RUN python -c "from huggingface_hub import hf_hub_download; hf_hub_download('${GGUF_DEPO}', '${GGUF}', local_dir='/modeller')" \
    && rm -rf /modeller/.cache

COPY app.py .
USER uygulama
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=180s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/saglik')" || exit 1

CMD ["python", "app.py"]
