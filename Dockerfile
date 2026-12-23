FROM node:20-alpine AS frontend
WORKDIR /ui
COPY frontend/roteadorhub-angular/package.json frontend/roteadorhub-angular/package-lock.json ./
RUN npm ci
COPY frontend/roteadorhub-angular/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ROTEADORHUB_DATA_DIR=/data
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 roteadorhub \
    && mkdir -p /data \
    && chown roteadorhub:roteadorhub /data
COPY backend/ ./
COPY --from=frontend /ui/dist/roteadorhub/browser ./static/
USER roteadorhub
EXPOSE 8787
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8787", "--workers", "1"]
