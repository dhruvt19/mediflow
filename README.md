# MediFlow

AI-Powered Healthcare Workflow Automation Platform — academic project.

This repository is built **phase by phase** following the MediFlow Project
Requirement / Roadmap document. Only the phase currently under development is
implemented; later phases are intentionally absent until their turn.

## Current status: Phase 1 — Foundation & Core Data Layer

Phase 1 delivers the production-grade foundation the rest of the project
builds on:

- FastAPI backend (modular monolith) with clean separation of API, schemas,
  services, repositories, security, and persistence.
- PostgreSQL as the system of record, managed through SQLAlchemy 2.0 and
  Alembic migrations.
- A single domain entity for this phase: `User` (doctor/admin roles).
- JWT-based authentication and reusable role-based authorization (RBAC).
- A minimal Next.js frontend shell: login page + role-aware protected area.
- Automated backend tests for authentication, RBAC, and persistence.

No patient data, clinical documents, AI/agent logic, RAG, appointments, or
audit-event infrastructure exists yet — those belong to later phases.

## Repository layout

```
Mediflow/
├── backend/            FastAPI application, tests, Alembic migrations
├── frontend/           Next.js application shell
├── docker-compose.yml  Local PostgreSQL for development
└── .env.example        Shared Postgres credentials for docker-compose
```

## Prerequisites

- Python 3.11+
- Node.js 18+
- Docker Desktop (for local PostgreSQL) — or a local PostgreSQL 14+ instance
  if Docker is unavailable on your machine.

## Getting started

### 1. Start PostgreSQL

```bash
cp .env.example .env
docker compose up -d
```

If Docker is not available, point `backend/.env`'s `DATABASE_URL` at any
local PostgreSQL 14+ instance instead.

### 2. Backend

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate            # Windows
# source .venv/bin/activate       # macOS/Linux
pip install -e ".[dev]"
cp .env.example .env               # then edit values as needed
alembic upgrade head
uvicorn app.main:app --reload
```

API docs: http://localhost:8000/docs

Run the test suite:

```bash
pytest
```

Run linting/formatting:

```bash
ruff check .
ruff format .
```

### 3. Frontend

```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev
```

App: http://localhost:3000

## Roles

Phase 1 supports exactly two roles: `doctor` and `admin`. Additional roles
will be introduced in later phases as required by the roadmap document.
