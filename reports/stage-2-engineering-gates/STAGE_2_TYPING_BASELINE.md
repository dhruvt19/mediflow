# Stage 2 typing baseline

Status: PASS for the explicit four-file strict boundary, not for the whole backend.

Mypy 2.4.1 is declared in dev dependencies and constrained with its actual transitive tooling dependencies. Strict targets are `app/llm/types.py`, `app/rag/models.py`, `app/rag/contracts.py`, and `app/rag/infrastructure/health.py`. These cover provider request/result types, retrieval evidence DTOs, embedding/retrieval contracts and infrastructure health types. Ordinary import following remains enabled; no global ignore-errors or broad missing-import escape was added.

Actual command from backend: `python -m mypy --config-file pyproject.toml`. Result: Success, no issues found in 4 source files. The initial real-runtime import closure exposed 15 errors in shared logging, observability and exception support. Corrections use explicit runtime handler marker keys, typed nullable identifiers, normalized outcome values, TYPE_CHECKING framework annotations, typed request correlation IDs, exception chain unions and a list conversion for validation errors. Pydantic field definitions are materialized before indexing. These are typed boundary corrections, not a claim that every application module is strict.

The negative runner imports the actual embedding protocol and supplies an incompatible value; real mypy rejects it. New/worsened Pylint errors are also blocked independently. Ruff lint and format cover backend source and shared engineering scripts according to the existing project configuration; no new global Pylint/Ruff blanket suppression was introduced.

Next expansion should cover repository interfaces, service adapters and API request/response boundaries as cohesive changes with meaningful tests. Do not append every backend module at once and hide errors with Any or ignore-errors. Preserve existing serialized field contracts, transaction ownership and provider admission behavior. Existing DTO-width warnings are visible in the Pylint ledger rather than erased by artificial class splits.

Exact-head hosted confirmation: https://github.com/dhruvt19/mediflow/actions/runs/44985356302 at `49b0399b3ab8072189dfac1666d73f5b7d79b2be`. Mandatory workflow passed. Current source-security and guarded-release limitations remain in the final verification report; no production approval is implied.
