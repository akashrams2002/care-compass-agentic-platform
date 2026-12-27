# Migration 004 read-only review

Reviewed on 2026-12-27 from `server/sql/004_h3_care_planning.sql`. The file was read only. It was **not applied**. The recovered PostgreSQL catalog still has none of the three H3 tables.

## Complete schema-operation inventory

The migration contains:

- 1 `BEGIN` and 1 `COMMIT` transaction delimiter.
- 3 `CREATE TABLE IF NOT EXISTS` statements.
- 6 `CREATE INDEX IF NOT EXISTS` statements, one of them unique and partial.
- 25 inline constraints in the three table definitions.
- 0 `ALTER TABLE` statements.
- 0 `DROP`, `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `GRANT`, or `REVOKE` statements. There are no triggers or functions.

### Tables and columns

`h3_care_plans` (20 columns):

`plan_id UUID NOT NULL`; `patient_id VARCHAR(64) NOT NULL`; `therapy_episode_id VARCHAR(64) NOT NULL`; `hospital_id VARCHAR(64) NOT NULL`; `status TEXT NOT NULL`; `plan_version INTEGER NOT NULL DEFAULT 1`; `row_version INTEGER NOT NULL DEFAULT 1`; `created_by TEXT NOT NULL`; `created_by_key TEXT NOT NULL`; `created_by_role TEXT NOT NULL`; `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`; `updated_by TEXT NOT NULL`; `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`; nullable `submitted_by TEXT`, `submitted_by_key TEXT`, `submitted_at TIMESTAMPTZ`, `approved_by TEXT`, `approved_by_key TEXT`, `approved_at TIMESTAMPTZ`, and `status_reason TEXT`.

`h3_care_plan_objectives` (8 columns):

`objective_id UUID NOT NULL`; `plan_id UUID NOT NULL`; `description TEXT NOT NULL`; `status TEXT NOT NULL DEFAULT 'ACTIVE'`; `created_by TEXT NOT NULL`; `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`; `updated_by TEXT NOT NULL`; `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`.

`h3_care_plan_tasks` (19 columns):

`task_id UUID NOT NULL`; `plan_id UUID NOT NULL`; nullable `objective_id UUID`; `title TEXT NOT NULL`; `task_type TEXT NOT NULL`; nullable `assigned_nurse_id VARCHAR(64)` and `due_at TIMESTAMPTZ`; `status TEXT NOT NULL DEFAULT 'OPEN'`; `origin TEXT NOT NULL DEFAULT 'clinician_entered'`; nullable `source_table TEXT`, `source_record_id VARCHAR(64)`, and `status_note TEXT`; `row_version INTEGER NOT NULL DEFAULT 1`; `created_by TEXT NOT NULL`; `created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`; `updated_by TEXT NOT NULL`; `updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`; nullable `completed_by TEXT` and `completed_at TIMESTAMPTZ`.

### All indexes

1. `uq_h3_care_plans_open_episode`: **unique** on `h3_care_plans(therapy_episode_id)` where status is not `COMPLETED` or `CANCELLED` (one non-terminal plan per episode).
2. `ix_h3_care_plans_patient`: `h3_care_plans(patient_id, created_at DESC)`.
3. `ix_h3_objectives_plan`: `h3_care_plan_objectives(plan_id, created_at)`.
4. `ix_h3_tasks_plan`: `h3_care_plan_tasks(plan_id, created_at)`.
5. `ix_h3_tasks_assignee_open`: `h3_care_plan_tasks(assigned_nurse_id)` where status is `OPEN` or `IN_PROGRESS`.
6. `ix_audit_log_h3_entity`: `audit_log(entity_type, entity_id)` where `scenario_id='H3_CARE_PLANNING'`.

### All constraints

**`h3_care_plans` — 8 constraints**

- `pk_h3_care_plans`: primary key on `plan_id`.
- `fk_h3_care_plans_patient`: `patient_id` references `patients(patient_id)`, `ON DELETE RESTRICT`.
- `fk_h3_care_plans_episode`: `therapy_episode_id` references `therapy_episodes(therapy_episode_id)`, `ON DELETE RESTRICT`.
- `fk_h3_care_plans_hospital`: `hospital_id` references `hospitals(hospital_id)`, `ON DELETE RESTRICT`.
- `ck_h3_care_plans_status`: status is one of `DRAFT`, `PENDING_REVIEW`, `APPROVED`, `ACTIVE`, `REVIEW_REQUIRED`, `COMPLETED`, `CANCELLED`.
- `ck_h3_care_plans_versions`: `plan_version` and `row_version` are at least 1.
- `ck_h3_care_plans_reason_length`: `status_reason` is null or at most 1,000 characters.
- `ck_h3_care_plans_separation_of_duties`: an `APPROVED` plan has both submitter and approver keys, and they differ.

**`h3_care_plan_objectives` — 4 constraints**

- `pk_h3_care_plan_objectives`: primary key on `objective_id`.
- `fk_h3_objectives_plan`: `plan_id` references `h3_care_plans(plan_id)`, `ON DELETE RESTRICT`.
- `ck_h3_objectives_status`: status is `ACTIVE`, `ACHIEVED`, or `DISCONTINUED`.
- `ck_h3_objectives_description`: trimmed description length is 1–500 characters.

**`h3_care_plan_tasks` — 13 constraints**

- `pk_h3_care_plan_tasks`: primary key on `task_id`.
- `fk_h3_tasks_plan`: `plan_id` references `h3_care_plans(plan_id)`, `ON DELETE RESTRICT`.
- `fk_h3_tasks_objective`: `objective_id` references `h3_care_plan_objectives(objective_id)`, `ON DELETE RESTRICT`.
- `fk_h3_tasks_nurse`: `assigned_nurse_id` references `nurses(nurse_id)`, `ON DELETE RESTRICT`.
- `ck_h3_tasks_type`: type is `CARE_ACTIVITY`, `FOLLOW_UP`, `COORDINATION`, or `DOCUMENTATION`.
- `ck_h3_tasks_status`: status is `OPEN`, `IN_PROGRESS`, `COMPLETED`, or `CANCELLED`.
- `ck_h3_tasks_origin`: origin is `clinician_entered` or `ai_suggestion_accepted`.
- `ck_h3_tasks_source_table`: source table is null or one of `therapy_sessions`, `intervention_cases`, `risk_register`.
- `ck_h3_tasks_source_pair`: `source_table` and `source_record_id` are either both null or both present.
- `ck_h3_tasks_title`: trimmed title length is 1–200 characters.
- `ck_h3_tasks_note_length`: status note is null or at most 1,000 characters.
- `ck_h3_tasks_row_version`: `row_version` is at least 1.
- `ck_h3_tasks_completion`: status is `COMPLETED` exactly when `completed_at` is not null.

## H3 endpoints that depend on the missing tables

The primary H3 router is mounted at `/api/h3`. Sarah exposes the same operations under `/api/sarah/copilot/care-planning`.

| Operation | H3 route | Table dependency from code |
| --- | --- | --- |
| Status | `GET /status` | Checks whether all three relations exist using `to_regclass`; returns persistence unavailable when any is missing. It does not read their rows. |
| Patient plan view | `GET /patients/{patient_id}/care-plan` | Does not require persistence. It checks relation availability and, with migration 004 absent, returns the source-backed view with `persistence_available=false`, no stored plan, and create permission disabled. |
| Review summary | `POST /patients/{patient_id}/review-summary` | Builds the view and can operate without the three H3 tables, but writes an audit record to `audit_log`. It was not called because it is a persistent write. |
| Create plan | `POST /patients/{patient_id}/care-plans` | Requires all three tables to be present; inserts into `h3_care_plans` and writes audit history. |
| Add objective | `POST /care-plans/{plan_id}/objectives` | Requires persistence; reads/locks `h3_care_plans`, inserts `h3_care_plan_objectives`, touches the plan, and writes audit history. |
| Update objective | `PATCH /care-plans/{plan_id}/objectives/{objective_id}` | Requires persistence; reads/updates `h3_care_plan_objectives`, touches `h3_care_plans`, and writes audit history. |
| Add task | `POST /care-plans/{plan_id}/tasks` | Requires persistence; inserts `h3_care_plan_tasks`, can validate an objective in `h3_care_plan_objectives`, touches the plan, and writes audit history. |
| Update task | `PATCH /care-plans/{plan_id}/tasks/{task_id}` | Requires persistence; reads/updates `h3_care_plan_tasks`, may validate an objective, touches the plan, and writes audit history. |
| Update task status | `POST /care-plans/{plan_id}/tasks/{task_id}/status` | Requires persistence; reads/updates `h3_care_plan_tasks`, touches the plan, and writes audit history. |
| Transition plan | `POST /care-plans/{plan_id}/transitions` | Requires persistence; reads/updates the plan and associated objective/task state and writes audit history. |
| Audit history | `GET /care-plans/{plan_id}/audit` | Calls `require_persistence` for all three relations, then reads the plan from `h3_care_plans` and entries from `audit_log`. |

Sarah route prefixes those paths with `/api/sarah/copilot/care-planning`; for example, its read view is `GET /api/sarah/copilot/care-planning/patients/{patient_id}` and its plan-create path is `POST /api/sarah/copilot/care-planning/patients/{patient_id}/care-plans`.

## Validation boundary

The browser check for the H3 workspace verified only that the Sarah UI opens. No H3 persistence endpoint was called. Do not infer that H3 care-plan storage works from that UI check. Migration 004 remains unapplied and no database files, records, or schema were modified during this review.
