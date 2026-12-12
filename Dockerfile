# Venator – one image: web app + background worker + LaTeX + headless Chromium.
#   docker build -t venator .
#   docker run -p 8000:8000 -v venator-data:/data --env-file .env venator

# ---------- 1. frontend ----------
FROM node:22-bookworm-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build            # writes to /src/backend/app/static

# ---------- 2. runtime ----------
FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    DATA_DIR=/data \
    PORT=8000

# LaTeX for Jake's template (no 4 GB texlive-full), OCR for scanned PDFs, fonts for the PDFs.
RUN apt-get update && apt-get install -y --no-install-recommends \
        texlive-latex-base texlive-latex-recommended texlive-latex-extra texlive-fonts-recommended \
        lmodern cm-super tesseract-ocr ca-certificates curl libatomic1 \
    && rm -rf /var/lib/apt/lists/* /usr/share/doc/* /usr/share/man/*

WORKDIR /app
COPY backend/scripts/install_tex_extras.sh /tmp/install_tex_extras.sh
# Icon fonts (fontawesome5) and a few fonts templates often use, without the 1.7 GB fonts-extra package.
RUN apt-get update && sed -i 's/\r$//' /tmp/install_tex_extras.sh && bash /tmp/install_tex_extras.sh && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*

COPY backend/requirements.txt .
RUN pip install -r requirements.txt \
    && python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

COPY backend/ /app/
COPY --from=web /src/backend/app/static /app/app/static

# Run as an unprivileged user (uid 1000 also suits Hugging Face Spaces).
RUN useradd -m -u 1000 venator && mkdir -p /data && chown -R venator:venator /data /app && chmod -R a+rx /ms-playwright
USER venator
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=60s --timeout=10s --start-period=40s CMD curl -fsS "http://127.0.0.1:${PORT}/api/system/health" || exit 1

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
