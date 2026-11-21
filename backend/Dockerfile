FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b AS build

WORKDIR /src
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml alembic.ini ./
COPY constraints-runtime-py312-linux.txt ./
COPY app ./app
COPY alembic ./alembic
RUN printf '%s\n' 'MediFlow backend' > README.md \
    && pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.15.0+cpu \
    && pip install --no-cache-dir -c constraints-runtime-py312-linux.txt .

FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin mediflow \
    && mkdir -p /var/lib/mediflow \
    && chown mediflow:mediflow /var/lib/mediflow

WORKDIR /app
COPY --from=build /usr/local /usr/local
COPY --from=build /src/alembic.ini /app/alembic.ini
COPY --from=build /src/alembic /app/alembic
COPY --from=build /src/app /app/app
COPY docker-entrypoint.sh /app/docker-entrypoint.sh
RUN sed -i 's/\r$//' /app/docker-entrypoint.sh \
    && chmod 755 /app/docker-entrypoint.sh \
    && chown -R mediflow:mediflow /app

USER mediflow
ENV TRAFFIC_STORE_PATH=/var/lib/mediflow/traffic-control.sqlite3
ENV APP_ENV=production FILE_STORAGE_ROOT=/var/lib/mediflow/patient-files PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/ready', timeout=2)"
ENTRYPOINT ["/app/docker-entrypoint.sh"]
