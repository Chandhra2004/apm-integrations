FROM node:24-bookworm-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/index.html frontend/vite.config.js ./
COPY frontend/src ./src
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APM_FRONTEND_DIST=/opt/apm/frontend/dist \
    APM_DATABASE_PATH=/var/lib/apm/apm-hashing-v1.db \
    APM_EMBEDDING_BACKEND=hashing \
    ENABLE_ADMIN_ENDPOINTS=false \
    ENABLE_SESSION_SOURCE_RESEARCH=false
WORKDIR /opt/apm/backend
COPY backend/requirements.txt ./
RUN sed '/^sentence-transformers$/d; /^pytest$/d' requirements.txt > /tmp/runtime-requirements.txt \
    && python -m pip install --no-cache-dir -r /tmp/runtime-requirements.txt \
    && useradd --create-home apm \
    && install -d -o apm -g apm /var/lib/apm
COPY backend/app ./app
COPY data/guides /opt/apm/data/guides
COPY --from=frontend /build/frontend/dist /opt/apm/frontend/dist
USER apm
EXPOSE 8000
HEALTHCHECK --interval=30s CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/api/health', timeout=3).close()"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
