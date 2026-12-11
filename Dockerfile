FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LAB_DB=/data/lab.db \
    LAB_HOST=0.0.0.0 \
    LAB_PORT=8000

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
RUN useradd --create-home --uid 1000 labsmart && mkdir -p /data && chown labsmart /data
USER labsmart

VOLUME /data
EXPOSE 8000
CMD ["python", "app/server.py"]
