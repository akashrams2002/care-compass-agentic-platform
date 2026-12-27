# Care Compass Agentic Platform

Care Compass is a local development platform for care-team coordination, patient operations, resilience monitoring, and agent-assisted workflows. It combines a React frontend, a FastAPI application, PostgreSQL persistence, and focused agent packages.

## Project layout

- `src/`, `public/` — React application and static assets.
- `backend/app/` — primary FastAPI application, routes, authentication, database access, and integrated C1/C2, H1–H6, and S3–S6 agent modules.
- `care_compass_c1/` through `care_compass_s6/` — standalone agent implementations and supporting tests.
- `server/` — Node/Express compatibility service and PostgreSQL SQL migrations. The browser application is validated against the FastAPI backend.
- `e2e/` — Playwright browser checks.
- `backend/tests/`, agent `tests/` directories — Python unit and integration checks.
- `scripts/` — local development and service helpers.
- `docs/` — design and integration notes.

The app's agent layers are organized around C1 classification/routing, C2 orchestration, Sarah's copilot, clinical H1–H6 workflows, and S3–S6 resilience/logistics capabilities. Several screens can open without their write workflow being available; see [Known limitations](#known-limitations).

## Requirements

- Node.js 20 or newer and npm.
- Python 3.11 or newer.
- PostgreSQL 15 or newer, running on a local development instance.
- Optional provider credentials for AI-backed workflows. Keep them in your local `.env` only.

## Local setup

1. Copy `.env.example` to `.env` and replace the local database password and session secret. Add provider keys only if you need those integrations. Never commit `.env`.
2. Create a dedicated local PostgreSQL role and an empty development database. Do not point this project at production or shared data.
3. Install the frontend and primary API dependencies:

   ```powershell
   npm ci
   py -3.11 -m venv backend/.venv
   .\backend\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   pip install -r backend/requirements.txt
   ```

4. Apply the reviewed baseline schema to the new development database in order. Run from the repository root with a local `psql` client:

   ```powershell
   psql -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 5432 -U care_compass_dev -d care_compass_dev -f server/sql/001_care_compass_schema.sql
   psql -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 5432 -U care_compass_dev -d care_compass_dev -f server/sql/002_patient_acuity_audit.sql
   psql -v ON_ERROR_STOP=1 -h 127.0.0.1 -p 5432 -U care_compass_dev -d care_compass_dev -f server/sql/003_normalize_icu_capacity.sql
   ```

   Review each migration before applying it. Migration `004_h3_care_planning.sql` is not part of the baseline setup documented here; review its DDL and H3 prerequisites before applying it to any database.

5. Start the API in one terminal:

   ```powershell
   .\backend\.venv\Scripts\Activate.ps1
   Set-Location backend
   python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
   ```

6. Start the frontend in another terminal from the repository root:

   ```powershell
   npm run dev
   ```

   Open `http://127.0.0.1:5173`. The API documentation is available at `http://127.0.0.1:8000/docs` while the API is running.

The repository also has Windows service helpers (`npm run local`, `npm run local:check`, `npm run local:stop`). Review `scripts/local.ps1` and `.env` settings before using them; they manage a local PostgreSQL cluster and app processes. Keep all database data outside source control.

## Synthetic local authentication

No shared demo username or password is published. For a local-only test account, set `CARECOMPASS_ENABLE_DEMO_ACCOUNTS=true` and configure `CARECOMPASS_DEMO_ACCOUNTS_JSON` in `.env` with credentials that exist only in your local environment. Use synthetic identities and a disposable local database.

Playwright reads the account from `CARECOMPASS_E2E_USER` and `CARECOMPASS_E2E_PASSWORD`. Set those variables in the current shell before running browser checks. Do not put them in source files, `.env.example`, test reports, or shell history.

## Tests

Frontend/unit tests:

```powershell
npm test
```

Backend tests:

```powershell
Set-Location backend
python -m pytest
```

End-to-end browser checks (with the frontend, API, local database, Chromium, and local synthetic account configured):

```powershell
$env:CARECOMPASS_E2E_USER = '<local-synthetic-user>'
$env:CARECOMPASS_E2E_PASSWORD = '<local-synthetic-password>'
npm run test:e2e
```

Playwright writes screenshots, traces, diagnostics, and JSON results under ignored `test-results/` and `playwright-report/` directories. Review artifacts locally before sharing; they can contain patient-like records, URLs, or environment details.

## Database and data safety

- Use only synthetic data in local development and tests.
- Never commit PostgreSQL data directories, dumps, backups, uploads, or unreviewed exports.
- Do not run import, scenario, patient-assignment, care-plan, leave, or IoT event workflows against a recovered or shared database.
- The SQL files are source-controlled migration definitions; applying them changes schema. Use a disposable local database and review SQL first.

## Known limitations

- The H3 care-planning UI can be explored, but H3 persistence requires migration 004, which has not been applied to the recovered development database reviewed in the handover notes.
- Operational agent submissions and scenario workflows have not been validated against a disposable database. UI visibility does not imply that an action is safe or persistence-ready.
- Some GIS, weather, and routing screens depend on external services and may be rate-limited or unavailable offline.
- The full 21-check E2E rerun after the recent dashboard and table-pagination fixes was interrupted during local validation. The two focused checks passed; see `HANDOVER_E2E_FIXES.md` for the evidence and follow-up needed.
- Role-specific screens require local accounts with the appropriate roles and remain untested where those accounts are unavailable.

## Handover checklist

1. Review [HANDOVER_E2E_FIXES.md](HANDOVER_E2E_FIXES.md), [E2E_REPORT.md](E2E_REPORT.md), and the migration/recovery notes before enabling workflows.
2. Create a new local database and local-only synthetic accounts; do not reuse recovered data or credentials.
3. Run frontend, backend, and E2E checks and review the resulting screenshots and traces locally.
4. Review all SQL migrations, especially migration 004, before any schema change.
5. Run a secret scanner on the proposed Git staging set and inspect the exact file manifest before pushing to a public remote.
