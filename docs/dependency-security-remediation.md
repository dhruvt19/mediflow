# Dependency security remediation

Date: 2 November 2026. Changes are uncommitted. No deployment or provider
completion calls were made. Existing application work was preserved.

## Frontend

The initial `npm audit --json` reported one critical, six high and 18 moderate
entries. These are dependency-tree findings, not proof of application exploitability.

Next.js and its ESLint configuration were updated together from 16.3.4 to
16.4.3. Compatible dependency-tree fixes were installed through npm and recorded
in the lockfile. Relevant resolved versions changed as follows:

- `sharp`: 0.35.4 to 0.35.5.
- `brace-expansion`: 1.1.18 to 1.1.21.
- `source-map-js`: 1.2.1 to 1.2.2.
- `undici`: 7.30.0 to 7.30.1.
- `vite`: 8.3.1 to 8.3.5.
- `zod`: 4.5.4 to 4.6.7.
- `vitest`: 5.0.2 to 5.0.5.

The final full audit reports **zero critical, zero high and 16 moderate**.
`npm audit --omit=dev --json` reports **zero advisories**. The remaining findings
are in development lint tooling, including minimatch and its dependants. npm's
proposed forced remediation would install ESLint 4, a breaking downgrade; it
was rejected. These findings remain open. No audit suppression was added.

Checks passed: all 133 frontend tests, TypeScript, ESLint, production build and
`npm ls --depth=0`. The build-generated `next-env.d.ts` changes were restored.
The local server was restarted with Next.js 16.4.3 in development mode for
HTTP localhost use; production HTTPS behavior was not deployment-tested.

Primary references: [Next.js security update](https://nextjs.org/blog/nextjs-security-update-october-14-2026)
and [16.4.3 release](https://github.com/vercel/next.js/releases/tag/v16.4.3).
Individual advisory URLs and affected ranges are retained in `security-before.json`.

## Backend

An audit tool was installed in a separate environment outside the repository.
It inspected the actual backend virtual environment. The initial pip-audit
output contained 65 advisory entries across 12 packages; some identifiers are
duplicated under aliases. This number is not 65 distinct vulnerabilities.

Compatible patch/minor fixes updated certifi, dnspython, filelock, PyJWT,
LangGraph checkpoint packages and SDK, setuptools and urllib3. These passed
519 isolated tests before the framework upgrade.

The old FastAPI, Uvicorn and MCP upper bounds prevented security fixes for
Starlette and MCP. Their coordinated replacement was first installed outside
the project environment and passed 533 isolated tests. The following tested
versions were then installed into the project environment:

- FastAPI 0.162.0, Starlette 1.3.1 and Uvicorn 0.54.0.
- MCP 1.30.0, retaining its 1.x API; sse-starlette 3.6.0.
- PyJWT 2.15.1.
- langgraph-checkpoint-postgres 3.1.3, checkpoint 4.3.1 and SDK 0.4.11.
- Pytest 9.2.0 and Pylint 4.1.3, including their compatible dependencies.

`pyproject.toml` records the new direct dependency bounds.
`constraints-security.txt` records reviewed transitive security floors. The
README installation command now applies that file. It is not a full lockfile:

```powershell
cd backend
.venv\Scripts\python.exe -m pip install -c constraints-security.txt -e ".[dev]"
```

The final pip-audit scan reports **no known vulnerabilities**. The private,
editable `mediflow-backend` package cannot be matched to a PyPI advisory entry
and is explicitly skipped by the scanner. This result does not audit the
application's own source or establish that no unknown vulnerability exists.

Final installed-environment checks passed: 533 isolated tests, three additional
isolated MCP contract tests, `pip check`, and Ruff checks on the recovery
utilities. The three MCP tests cover the agent import boundary, safe error
mapping and asynchronous event-loop behavior. These counts do not constitute
a complete backend regression.

Warnings remain: deprecated Starlette HTTP status aliases, its AnyIO portal
alias, and existing Pydantic field metadata. No assertions were weakened and
warnings were not suppressed to obtain a pass.

The checkpoint driver still defines ten package migrations (versions 0–9),
matching the protected storage contract. Its updated reader successfully
decoded all 1,684 latest root workflows from the isolated damaged-state
restore. No package setup or migration ran on the original cluster.

Primary examples behind the coordinated upgrade:
[Starlette Range-header denial of service](https://github.com/advisories/GHSA-7f5h-v6xp-fcq8)
and [MCP DNS rebinding defaults](https://github.com/advisories/GHSA-9h52-p55h-vw2f).
Runtime exposure varies: this application's MCP path is in process, and these
dependency findings are not evidence that an unauthenticated MCP HTTP server
was exposed by the application.

## Connected verification and limits

The clean, separately approved database on port 5545 passed actual HTTP checks:
backend health, doctor login, administrator login through the Next.js proxy,
authenticated patient page rendering, and a patient creation/replay through
the proxy and FastAPI to PostgreSQL. The replay returned the same result with
exactly one patient and one idempotency record. This used a new synthetic test
patient. It did not simulate response loss or exercise the complete workflow.

Protected Phase-12 verification on port 5543 remains blocked. Its original
tables and records are still missing; the source remains stopped and archived.
There was no production deployment, concurrency/load acceptance, external
provider acceptance or browser automation in this task.

Evidence lives in `audit/2026-11-02/evidence`: `security-before.json`,
`security-after.json`, `security-production.json`, the `security-*.log` files,
`python-security-before.json`, `python-security-after.json`,
`python-security-final-tests.log`, `python-security-mcp-tests.log`,
`python-security-final-pip-check.txt` and `clean-activation-verification.json`.
Pre-update frontend manifests were saved there before changing dependencies.
