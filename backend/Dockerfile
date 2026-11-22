FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b AS build

WORKDIR /src
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml alembic.ini ./
COPY constraints-runtime-py312-linux.txt constraints-bootstrap.txt ./
RUN pip install --only-binary=:all: --no-cache-dir --report provenance-bootstrap.json -r constraints-bootstrap.txt \
    && pip install --only-binary=:all: --no-cache-dir --report provenance-torch.json \
        --index-url https://download.pytorch.org/whl/cpu torch==2.15.0+cpu \
    && python -c "import tomllib; from pathlib import Path; p=tomllib.loads(Path('pyproject.toml').read_text()); Path('runtime-requirements.txt').write_text(chr(10).join(p['project']['dependencies']))" \
    && pip install --only-binary=:all: --no-cache-dir --report provenance-runtime.json \
        -c constraints-runtime-py312-linux.txt -c constraints-bootstrap.txt -r runtime-requirements.txt
COPY README.md ./README.md
COPY app ./app
COPY alembic ./alembic
RUN pip install --only-binary=:all: --no-cache-dir --no-build-isolation --report provenance-application.json \
        -c constraints-runtime-py312-linux.txt -c constraints-bootstrap.txt . \
    && pip check

FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b

# Uninstall the base pip metadata before merging the verified build installation.
COPY constraints-bootstrap.txt /tmp/constraints-bootstrap.txt
RUN pip install --only-binary=:all: --no-cache-dir -r /tmp/constraints-bootstrap.txt \
    && rm /tmp/constraints-bootstrap.txt

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 zlib1g \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin mediflow \
    && mkdir -p /var/lib/mediflow \
    && chown mediflow:mediflow /var/lib/mediflow

WORKDIR /app
COPY --from=build /usr/local /usr/local
COPY --from=build /src/alembic.ini /app/alembic.ini
COPY --from=build /src/alembic /app/alembic
COPY --from=build /src/app /app/app
COPY --from=build /src/provenance-*.json /app/provenance/
COPY docker-entrypoint.sh /app/docker-entrypoint.sh
RUN sed -i 's/\r$//' /app/docker-entrypoint.sh \
    && chmod 755 /app/docker-entrypoint.sh \
    && chown -R mediflow:mediflow /app

# Apply published OS fixes without changing the constrained Python dependency layer.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libc6=2.41-12+deb13u5 libc-bin=2.41-12+deb13u5 \
    && rm -rf /var/lib/apt/lists/*

USER mediflow
ENV TRAFFIC_STORE_PATH=/var/lib/mediflow/traffic-control.sqlite3
ENV APP_ENV=production FILE_STORAGE_ROOT=/var/lib/mediflow/patient-files PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/ready', timeout=2)"
ENTRYPOINT ["/app/docker-entrypoint.sh"]
