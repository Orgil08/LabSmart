FROM node:22-alpine AS scanner
RUN npm install --ignore-scripts --no-audit --no-fund --prefix /scanner jsqr@1.4.0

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
COPY --from=scanner /scanner/node_modules/jsqr/dist/jsQR.js ./app/static/scanner.js
COPY --from=scanner /scanner/node_modules/jsqr/LICENSE ./app/static/jsqr-LICENSE
RUN useradd --create-home --uid 1000 labsmart && mkdir -p /data && chown labsmart /data
USER labsmart

VOLUME /data
EXPOSE 8000
CMD ["python", "app/server.py"]
