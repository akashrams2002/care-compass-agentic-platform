-- Roll back 004_h3_care_planning.sql.
--
-- Drops only the H3 tables and the H3 audit index. Existing Care Compass tables
-- and rows are untouched. H3 audit_log rows (scenario_id='H3_CARE_PLANNING')
-- are intentionally retained as the historical record; export the h3_* tables
-- first if their content must be preserved:
--   pg_dump ... -t h3_care_plans -t h3_care_plan_objectives -t h3_care_plan_tasks

BEGIN;
DROP INDEX IF EXISTS "ix_audit_log_h3_entity";
DROP TABLE IF EXISTS "h3_care_plan_tasks";
DROP TABLE IF EXISTS "h3_care_plan_objectives";
DROP TABLE IF EXISTS "h3_care_plans";
COMMIT;
