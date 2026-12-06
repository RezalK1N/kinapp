# syntax=docker/dockerfile:1
# API Kinapp (Django + gunicorn). Deux étapes : les dépendances sont installées dans un
# venv à part, l'image finale ne garde que le venv et le code (pas de pip, pas de cache).
ARG PYTHON_IMAGE=python:3.13-slim-trixie

FROM ${PYTHON_IMAGE} AS deps
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /venv
COPY requirements.lock /tmp/requirements.lock
RUN /venv/bin/pip install --require-virtualenv -r /tmp/requirements.lock

FROM ${PYTHON_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH=/venv/bin:$PATH \
    DJANGO_DEBUG=false MEDIA_ROOT=/data/media STATIC_ROOT=/app/staticfiles
WORKDIR /app
RUN useradd --uid 4677 --no-create-home --shell /usr/sbin/nologin kinapp \
    && mkdir -p /data/media /data/photos && chown kinapp:kinapp /data/media /data/photos
COPY --from=deps /venv /venv
COPY . .
# Fichiers statiques de l'admin, figés dans l'image (servis par whitenoise).
RUN DJANGO_SECRET_KEY=build-uniquement KINAPP_ALLOW_MOCK_IN_PROD=1 python manage.py collectstatic --noinput -v0 \
    && chmod +x docker/entrypoint.sh

USER kinapp
EXPOSE 7746
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 CMD ["python", "docker/healthcheck.py"]
ENTRYPOINT ["docker/entrypoint.sh"]
CMD ["serve"]
