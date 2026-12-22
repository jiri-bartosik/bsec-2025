# The whole app: the map is built here and served by FastAPI
FROM node:22-slim AS frontend
WORKDIR /build
COPY frontend/app/package.json frontend/app/package-lock.json ./
RUN npm ci
COPY frontend/app .
ARG VITE_MAPY_API_KEY=""
RUN VITE_MAPY_API_KEY="$VITE_MAPY_API_KEY" npm run build

FROM python:3.12-slim
WORKDIR /opt/app
COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY api/pyproject.toml api/main.py ./
COPY api/app app
COPY --from=frontend /build/dist static

RUN useradd --system --no-create-home app
USER app

EXPOSE 8000

# urlopen raises on 503, so the check fails when the database is unreachable
HEALTHCHECK --interval=30s --timeout=10s --start-period=10s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=8)"]

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
