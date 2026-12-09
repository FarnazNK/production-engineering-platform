FROM python:3.13-alpine
WORKDIR /app
ARG VERSION=dev
ENV APP_VERSION=${VERSION} PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN apk upgrade --no-cache && pip install --no-cache-dir -r requirements.txt && pip uninstall -y pip setuptools wheel
COPY factory ./factory
USER 65532:65532
EXPOSE 8080
CMD ["uvicorn", "factory.api:app", "--host", "0.0.0.0", "--port", "8080", "--no-proxy-headers", "--timeout-graceful-shutdown", "10"]
