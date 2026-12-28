FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --system --uid 10001 --create-home provia \
    && mkdir -p /app/staticfiles /app/private_media \
    && chown provia:provia /app/staticfiles /app/private_media
COPY manage.py .
COPY provia ./provia
RUN DEBUG=1 python manage.py collectstatic --noinput
USER provia
CMD ["gunicorn", "provia.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--access-logfile", "-"]
