FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DJANGO_DEBUG=false
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN DJANGO_SECRET_KEY=build KINAPP_ALLOW_MOCK_IN_PROD=1 python manage.py collectstatic --noinput \
    && useradd --uid 4677 --create-home kinapp && mkdir -p /data/media && chown kinapp /data/media

USER kinapp
ENV MEDIA_ROOT=/data/media
EXPOSE 7746
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn kinapp.wsgi --bind 0.0.0.0:7746 --workers 3 --access-logfile -"]
