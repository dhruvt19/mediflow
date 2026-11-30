FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b AS build

# Every install below uses --only-binary=:all:, so the build needs no compiler or libpq headers.
WORKDIR /src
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

FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b

# Remove the base image's pip so its metadata cannot duplicate the verified build installation
# (pip 26.3 from constraints-bootstrap.txt) merged below.
RUN python -m pip uninstall --yes --no-cache-dir pip

# OS layer (AUD-036):
# - psycopg[binary] bundles its own libpq (psycopg.pq.__impl__ == "binary"), so Debian libpq5 and
#   its Kerberos/LDAP/SASL dependency tree are not installed.
# - Published Debian 13 security updates not yet in the base digest are pinned explicitly; refresh
#   with `apt list --upgradable` whenever the base digest changes.
# - The unused mount(8)/umount(8) package is purged and setuid/setgid bits are cleared, so the
#   nonroot runtime user has no privileged helper binaries.
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade \
        libc6=2.41-12+deb13u5 libc-bin=2.41-12+deb13u5 \
        libzstd1=1.5.7+dfsg-1+deb13u1 \
        passwd=1:4.17.4-2+deb13u1 login.defs=1:4.17.4-2+deb13u1 \
    && apt-get purge -y mount \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin mediflow \
    && mkdir -p /var/lib/mediflow \
    && chown mediflow:mediflow /var/lib/mediflow \
    && find / -xdev -type f -perm /6000 -exec chmod a-s {} +

WORKDIR /app
# Copy only what the build stage added; the interpreter and standard library already come from
# the identical base digest.
COPY --from=build /usr/local/bin /usr/local/bin
COPY --from=build /usr/local/lib/python3.12/site-packages /usr/local/lib/python3.12/site-packages
COPY --from=build /src/alembic.ini /app/alembic.ini
COPY --from=build /src/alembic /app/alembic
COPY --from=build /src/app /app/app
COPY --from=build /src/provenance-*.json /app/provenance/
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
