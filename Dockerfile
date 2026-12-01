FROM python:3.13-slim-trixie

ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    GPIOZERO_PIN_FACTORY=lgpio

WORKDIR /app
COPY requirements.txt requirements-docker.txt ./
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements-docker.txt
COPY booth ./booth

WORKDIR /tmp
USER 1000:1000
ENTRYPOINT ["python", "-m", "booth", "--data-dir", "/data"]
