-- Care Compass H3 Care Planning Agent: governed care-plan coordination layer.
--
-- Additive migration. It creates three new tables plus one partial index on
-- audit_log, and does not alter columns, update, or delete any existing row. Each H3 plan is anchored to the
-- existing, authoritative therapy_episodes record (the approved schema's
-- care-plan record, including care_plan_tier); H3 never copies or modifies
-- patients, therapy_episodes, therapy_sessions, intervention_cases, or
-- nurse_patient_assignment.
--
-- Apply:    psql ... -v ON_ERROR_STOP=1 -f server/sql/004_h3_care_planning.sql
-- Rollback: psql ... -v ON_ERROR_STOP=1 -f server/sql/004_h3_care_planning_rollback.sql
--           (drops only the three h3_* tables; H3 audit_log rows are retained)

BEGIN;

CREATE TABLE IF NOT EXISTS "h3_care_plans" (
  "plan_id" UUID NOT NULL,
  "patient_id" VARCHAR(64) NOT NULL,
  "therapy_episode_id" VARCHAR(64) NOT NULL,
  "hospital_id" VARCHAR(64) NOT NULL,
  "status" TEXT NOT NULL,
  "plan_version" INTEGER NOT NULL DEFAULT 1,
  "row_version" INTEGER NOT NULL DEFAULT 1,
  "created_by" TEXT NOT NULL,
  "created_by_key" TEXT NOT NULL,
  "created_by_role" TEXT NOT NULL,
  "created_at" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  "updated_by" TEXT NOT NULL,
  "updated_at" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  "submitted_by" TEXT,
  "submitted_by_key" TEXT,
  "submitted_at" TIMESTAMPTZ,
  "approved_by" TEXT,
  "approved_by_key" TEXT,
  "approved_at" TIMESTAMPTZ,
  "status_reason" TEXT,
  CONSTRAINT "pk_h3_care_plans" PRIMARY KEY ("plan_id"),
  CONSTRAINT "fk_h3_care_plans_patient" FOREIGN KEY ("patient_id") REFERENCES "patients"("patient_id") ON DELETE RESTRICT,
  CONSTRAINT "fk_h3_care_plans_episode" FOREIGN KEY ("therapy_episode_id") REFERENCES "therapy_episodes"("therapy_episode_id") ON DELETE RESTRICT,
  CONSTRAINT "fk_h3_care_plans_hospital" FOREIGN KEY ("hospital_id") REFERENCES "hospitals"("hospital_id") ON DELETE RESTRICT,
  CONSTRAINT "ck_h3_care_plans_status" CHECK ("status" IN ('DRAFT','PENDING_REVIEW','APPROVED','ACTIVE','REVIEW_REQUIRED','COMPLETED','CANCELLED')),
  CONSTRAINT "ck_h3_care_plans_versions" CHECK ("plan_version" >= 1 AND "row_version" >= 1),
  CONSTRAINT "ck_h3_care_plans_reason_length" CHECK ("status_reason" IS NULL OR char_length("status_reason") <= 1000),
  -- Defence in depth for the application rule: an APPROVED plan must carry a
  -- submitter and an approver who are different authenticated people. A model
  -- has no session identity and cannot supply either.
  CONSTRAINT "ck_h3_care_plans_separation_of_duties" CHECK (
    "status" <> 'APPROVED' OR (
      "approved_by_key" IS NOT NULL AND "submitted_by_key" IS NOT NULL
      AND "approved_by_key" <> "submitted_by_key"
    )
  )
);

-- At most one non-terminal H3 plan per therapy episode: prevents duplicate plans.
CREATE UNIQUE INDEX IF NOT EXISTS "uq_h3_care_plans_open_episode"
  ON "h3_care_plans" ("therapy_episode_id")
  WHERE "status" NOT IN ('COMPLETED','CANCELLED');
CREATE INDEX IF NOT EXISTS "ix_h3_care_plans_patient" ON "h3_care_plans" ("patient_id", "created_at" DESC);

CREATE TABLE IF NOT EXISTS "h3_care_plan_objectives" (
  "objective_id" UUID NOT NULL,
  "plan_id" UUID NOT NULL,
  "description" TEXT NOT NULL,
  "status" TEXT NOT NULL DEFAULT 'ACTIVE',
  "created_by" TEXT NOT NULL,
  "created_at" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  "updated_by" TEXT NOT NULL,
  "updated_at" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CONSTRAINT "pk_h3_care_plan_objectives" PRIMARY KEY ("objective_id"),
  CONSTRAINT "fk_h3_objectives_plan" FOREIGN KEY ("plan_id") REFERENCES "h3_care_plans"("plan_id") ON DELETE RESTRICT,
  CONSTRAINT "ck_h3_objectives_status" CHECK ("status" IN ('ACTIVE','ACHIEVED','DISCONTINUED')),
  CONSTRAINT "ck_h3_objectives_description" CHECK (char_length(btrim("description")) BETWEEN 1 AND 500)
);
CREATE INDEX IF NOT EXISTS "ix_h3_objectives_plan" ON "h3_care_plan_objectives" ("plan_id", "created_at");

CREATE TABLE IF NOT EXISTS "h3_care_plan_tasks" (
  "task_id" UUID NOT NULL,
  "plan_id" UUID NOT NULL,
  "objective_id" UUID,
  "title" TEXT NOT NULL,
  "task_type" TEXT NOT NULL,
  "assigned_nurse_id" VARCHAR(64),
  "due_at" TIMESTAMPTZ,
  "status" TEXT NOT NULL DEFAULT 'OPEN',
  "origin" TEXT NOT NULL DEFAULT 'clinician_entered',
  "source_table" TEXT,
  "source_record_id" VARCHAR(64),
  "status_note" TEXT,
  "row_version" INTEGER NOT NULL DEFAULT 1,
  "created_by" TEXT NOT NULL,
  "created_at" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  "updated_by" TEXT NOT NULL,
  "updated_at" TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  "completed_by" TEXT,
  "completed_at" TIMESTAMPTZ,
  CONSTRAINT "pk_h3_care_plan_tasks" PRIMARY KEY ("task_id"),
  CONSTRAINT "fk_h3_tasks_plan" FOREIGN KEY ("plan_id") REFERENCES "h3_care_plans"("plan_id") ON DELETE RESTRICT,
  CONSTRAINT "fk_h3_tasks_objective" FOREIGN KEY ("objective_id") REFERENCES "h3_care_plan_objectives"("objective_id") ON DELETE RESTRICT,
  CONSTRAINT "fk_h3_tasks_nurse" FOREIGN KEY ("assigned_nurse_id") REFERENCES "nurses"("nurse_id") ON DELETE RESTRICT,
  CONSTRAINT "ck_h3_tasks_type" CHECK ("task_type" IN ('CARE_ACTIVITY','FOLLOW_UP','COORDINATION','DOCUMENTATION')),
  CONSTRAINT "ck_h3_tasks_status" CHECK ("status" IN ('OPEN','IN_PROGRESS','COMPLETED','CANCELLED')),
  CONSTRAINT "ck_h3_tasks_origin" CHECK ("origin" IN ('clinician_entered','ai_suggestion_accepted')),
  CONSTRAINT "ck_h3_tasks_source_table" CHECK ("source_table" IS NULL OR "source_table" IN ('therapy_sessions','intervention_cases','risk_register')),
  CONSTRAINT "ck_h3_tasks_source_pair" CHECK (("source_table" IS NULL) = ("source_record_id" IS NULL)),
  CONSTRAINT "ck_h3_tasks_title" CHECK (char_length(btrim("title")) BETWEEN 1 AND 200),
  CONSTRAINT "ck_h3_tasks_note_length" CHECK ("status_note" IS NULL OR char_length("status_note") <= 1000),
  CONSTRAINT "ck_h3_tasks_row_version" CHECK ("row_version" >= 1),
  CONSTRAINT "ck_h3_tasks_completion" CHECK (("status" = 'COMPLETED') = ("completed_at" IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS "ix_h3_tasks_plan" ON "h3_care_plan_tasks" ("plan_id", "created_at");
CREATE INDEX IF NOT EXISTS "ix_h3_tasks_assignee_open" ON "h3_care_plan_tasks" ("assigned_nurse_id") WHERE "status" IN ('OPEN','IN_PROGRESS');

-- H3 audit history is read by entity type and plan id.
CREATE INDEX IF NOT EXISTS "ix_audit_log_h3_entity"
  ON "audit_log" ("entity_type", "entity_id")
  WHERE "scenario_id" = 'H3_CARE_PLANNING';

COMMIT;
