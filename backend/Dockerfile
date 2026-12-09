# API, worker and scheduler all run from this image (different commands in docker-compose.prod.yml).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PLAYWRIGHT_BROWSERS_PATH=/ms-playwright PYTHONUNBUFFERED=1
WORKDIR /app

# Playwright's bundled Node needs libatomic; bundled Noto/DejaVu fonts ensure reliable offline rendering.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libatomic1 fonts-noto-core fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
# Chromium renders the post images; --with-deps installs the system libraries it needs.
RUN uv run --no-sync playwright install --with-deps chromium

COPY . .
RUN useradd --create-home app && chown -R app:app /app
USER app

EXPOSE 8000
CMD ["uv", "run", "--no-sync", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
