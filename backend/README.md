# MediFlow backend engineering environment

The canonical backend environment is Linux on Python 3.12, using the pinned base image in `Dockerfile`, CPU PyTorch and the checked runtime/CI constraints. Native Windows developers should use Docker for the backend. The Linux runtime constraints include native Linux packages and are not a native Windows installation recipe. An existing Windows virtualenv can be used for documented diagnostics but does not establish an equivalent clean Linux installation.

From the repository root, build the application image:

```sh
docker build --tag mediflow-api:local backend
```

On the supported Linux CI/development host, from this directory:

```sh
python -m pip install -r constraints-bootstrap.txt
python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0+cpu
python -m pip install -c constraints-runtime-py312-linux.txt -c constraints-ci.txt -e '.[dev]'
python -m pip check
python -m ruff check . ../scripts --config pyproject.toml
python -m ruff format --check . ../scripts --config pyproject.toml
python -m mypy --config-file pyproject.toml
python run_offline_tests.py
```

The ordinary test runner selects the documented provider-free suite and rejects unexpected skips. Do not run unqualified database tests against the existing `.env.test`: PostgreSQL 5543 is protected.

Fresh connected acceptance uses test-owned identities, new memory-backed containers, receipt-bound database guards, an isolated synthetic corpus and checksum-verified public model revisions:

```sh
python -m phase12_e2e.ephemeral_environment --suite connected --evidence-dir ../audit/connected
```

Docker must be available with the image digests declared in the provisioner. This setup does not use the developer's existing database, search indexes, model token, provider key or quota store. It removes only the newly created resources after verifying their ownership. Real hosted inference is excluded; the connected retrieval path uses actual local embedding/reranking models.

Schema migration is an explicit operation, separate from application startup. Never migrate or restore a shared database as an incidental part of a build or test. Refer to the [operator runbook](../OPERATOR_RUNBOOK.md), [release scope](../RELEASE_SCOPE.md) and the current Stage 2 evidence before operating retained resources.
