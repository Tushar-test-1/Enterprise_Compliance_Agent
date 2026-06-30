FROM node:22-alpine AS frontend-builder

ARG ENTRA_SPA_CLIENT_ID
ARG ENTRA_TENANT_ID

WORKDIR /app/frontend
COPY frontend/package.json ./
COPY frontend/tsconfig.json ./
COPY frontend/tsconfig.app.json ./
COPY frontend/vite.config.ts ./
COPY frontend/index.html ./
COPY frontend/src ./src

RUN npm ci

ENV NODE_ENV=production
ENV VITE_ENTRA_SPA_CLIENT_ID=$ENTRA_SPA_CLIENT_ID
ENV VITE_ENTRA_TENANT_ID=$ENTRA_TENANT_ID

RUN npm run build

FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV APP_ENV=production

WORKDIR /app

COPY backend/pyproject.toml ./backend/pyproject.toml
COPY backend/README.md ./backend/README.md
COPY backend/app ./backend/app
COPY --from=frontend-builder /app/frontend/dist ./backend/static

RUN python -m pip install --upgrade pip && \
    pip install ./backend

EXPOSE 8080

WORKDIR /app/backend
ENTRYPOINT ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
