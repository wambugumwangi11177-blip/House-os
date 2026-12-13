FROM postgres:18-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv ca-certificates tesseract-ocr libstdc++6 \
    && rm -rf /var/lib/apt/lists/* && python3 -m venv /opt/house
ENV PATH="/opt/house/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv/house
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY execution execution
COPY orchestration orchestration
COPY directives directives
COPY frontend frontend
USER postgres
ENTRYPOINT []
CMD ["sh","-c","exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --no-access-log"]
