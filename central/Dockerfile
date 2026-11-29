FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 CENTRAL_DATA_DIR=/data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
VOLUME /data
CMD ["sh", "-c", "uvicorn central:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
