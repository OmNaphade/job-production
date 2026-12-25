FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt

COPY jobalert ./jobalert
COPY config.yaml ./config.yaml

# Railway should run this image as a scheduled one-shot service with one of:
# python -m jobalert.worker
# python -m jobalert.notification_worker
CMD ["python", "-m", "jobalert.worker"]
