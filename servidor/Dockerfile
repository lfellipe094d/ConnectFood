# ConnectFood servidor (nuvem). No Render: Root Directory = servidor
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data HOST=0.0.0.0 PORT=8000
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Roda como root de propósito: o disco persistente do Render é montado com dono root.
RUN mkdir -p /data
VOLUME /data
EXPOSE 8000
CMD ["python", "main.py"]
