FROM node:24-bookworm-slim AS frontend
WORKDIR /build
RUN npm install --global pnpm@11.25.0
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY scripts/vite.mjs scripts/
COPY public/ public/
COPY src/ src/
COPY index.html tsconfig.json vite.config.ts ./
RUN pnpm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SG_FILES=/data/files
WORKDIR /app
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --requirement /tmp/requirements.txt \
    && groupadd --gid 10001 shiguang && useradd --uid 10001 --gid 10001 --no-create-home shiguang \
    && install -d -m 0700 -o shiguang -g shiguang /data/files
COPY backend/ backend/
COPY alembic.ini ./
COPY --from=frontend /build/dist ./dist
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers", "--no-access-log"]
