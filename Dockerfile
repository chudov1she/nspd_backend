FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
# Stable path inside image (avoids missing ~/.cache after rebuilds / user mismatch)
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    xvfb \
    xauth \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt

# Playwright: OS deps + full Chromium (map flow needs full browser, not headless-shell only)
RUN python -m playwright install-deps chromium \
    && python -m playwright install chromium

COPY . .

EXPOSE 8000

CMD ["sh", "-c", "xvfb-run -a -s \"-screen 0 1920x1080x24\" uvicorn app.main:app --host 0.0.0.0 --port 8000"]
