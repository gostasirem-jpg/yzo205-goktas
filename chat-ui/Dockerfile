FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    API_URL=http://llm-api:8000 \
    SES_MODELI=/opt/sesler/tr_TR-dfki-medium.onnx \
    SES_MODELI_EN=/opt/sesler/en_US-ryan-medium.onnx

RUN useradd --create-home --uid 1000 uygulama

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# v4: Türkçe ve İngilizce Piper sesleri imaja indirilir (K35, K41). İkisinin lisansı da CC BY-NC-SA 4.0
RUN python -m piper_tts.download_voices --data-dir /opt/sesler tr_TR-dfki-medium en_US-ryan-medium

COPY .streamlit ./.streamlit
COPY app.py .

USER uygulama

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health')" || exit 1

CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
