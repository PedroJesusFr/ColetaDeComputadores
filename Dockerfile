FROM node:24-alpine AS dashboard
WORKDIR /build
COPY dashboard/package*.json ./
RUN npm ci
COPY dashboard/ ./
RUN npm run build

FROM python:3.13-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 LANO_CONTAINER=1
RUN apt-get update && apt-get install -y --no-install-recommends nginx \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 inventory \
    && useradd --uid 10001 --gid inventory --no-create-home inventory
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY server/ ./server/
COPY collector/ ./collector/
COPY docker/ ./docker/
COPY --from=dashboard /build/dist/ ./dashboard/dist/
USER inventory
EXPOSE 5173 8001 8002
HEALTHCHECK --interval=20s --timeout=8s --start-period=30s --retries=3 CMD ["python", "docker/health.py"]
CMD ["python", "docker/runtime.py"]
