FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UPLOAD_DIR=/app/uploads \
    DELIVERY_PROOF_DIR=/app/delivery_proofs

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN mkdir -p /app/uploads /app/delivery_proofs

EXPOSE 8000

CMD ["python", "scripts/docker_entrypoint.py"]
