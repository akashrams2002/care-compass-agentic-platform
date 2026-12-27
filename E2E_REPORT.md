# Care Compass E2E report — PostgreSQL online

Date: 2026-12-27  
Frontend: `http://127.0.0.1:5173`  
Backend: `http://127.0.0.1:8000`  
Database: existing PostgreSQL cluster at `127.0.0.1:55432`

## Result

| Measure | Count |
| --- | ---: |
| Browser checks run | 21 |
| Passed | 19 |
| Failed | 2 |
| Blocked browser checks | 0 |
| Untested browser checks in this suite | 0 |

The Playwright run completed with 19 passed and 2 failed. The Head Nurse login used the documented synthetic `the configured local Head Nurse account` account. The test suite only navigated screens and left action forms unsent. No operational scenario, patient assignment, care-plan change, or IoT event was submitted.

### Passed checks

- Nurse Mobility and Leave & Coverage screens render.
- Integrated Agents catalogue, C1 routing form, C2 orchestration guard, and S3–S6 forms render. No agent requests were submitted.
- Sarah lists H1–H6; the H1, H2, H3, H4, H5, and H6 workspaces open without submitting an action.
- Operations Copilot opens with an empty, unsent prompt.
- Scenario access is correctly role-gated for the Head Nurse account.
- IoT device simulator route opens without sending an event.

### Failed checks

1. **Dashboard database-backed status.** Login returned HTTP 200. Authenticated reads for the dashboard’s operational tables returned HTTP 200, with no API 4xx/5xx response. In the browser, `GET /api/health` was aborted after the frontend’s 4-second timeout (`net::ERR_ABORTED`). The UI remained `POSTGRES OFFLINE` and displayed `Demo preview data`. Clicking the dashboard’s read-only **Refresh data** control did not clear the status. The check therefore failed the requirement to prove the frontend is showing database-backed data, despite successful table-read responses. A direct read-only request to `/api/health` from the local shell returned HTTP 200 in 829 ms during diagnosis, so this result points to a browser-path/timing or frontend state problem rather than a consistently unavailable health endpoint.
2. **Patient Command Center navigation.** Playwright found the visible and enabled `Patient Command Center` button, but its click did not complete within 30 seconds. The exact failure was `TimeoutError: locator.click`; the call log ended at “performing click action.” No backend API error was recorded for this check. The likely area to investigate is browser main-thread responsiveness while the dashboard loads its broad table reads; this is not yet confirmed as the cause.

## Database and API evidence

The read-only PostgreSQL verification is documented in [`POSTGRES_RECOVERY_VERIFICATION.md`](POSTGRES_RECOVERY_VERIFICATION.md). It found 27 manifest tables with matching columns, plus the existing `nurse_leave_requests` table. The three H3 tables are absent. They were not created.

The previous authenticated API verification returned HTTP 200 for `/api/health`, nine table-read endpoints (`hospitals`, `patients`, `nurses`, `resilience_alerts`, `therapy_episodes`, `therapy_sessions`, `nurse_patient_assignment`, `intervention_cases`, and `risk_register`), and `GET /api/nurse-leave`. In this browser run, completed authenticated table reads and nurse-leave reads returned HTTP 200, with **0 API error responses**. The health call in the browser was cancelled by the frontend timeout before a response was recorded. Some in-flight `GET /api/nurse-leave` and table reads were later cancelled with `net::ERR_ABORTED` when the browser navigated away; these were not HTTP errors and did not change database records.

The retained diagnostics contain 2 console errors and 0 page exceptions: a resource returned 404 during suite setup, and a resource returned 400 on the Integrated Agents screen. Neither produced a captured API error response; their console messages did not expose resource URLs. The collector also recorded 16 cancelled GET requests while leaving the IoT route (15 `nurse-leave` reads and one `therapy_episodes` read); these were navigation cancellations. The dashboard health timeout is the failed request tied to a failed assertion.

## Blocked and untested workflows

These were intentionally not submitted against the recovered database:

- C1 routing, C2 orchestration, and S3–S6 analysis requests.
- H1–H6 clinical, assignment, eligibility, coordination, and care-planning submissions.
- H3 review-summary request (the handler writes an audit record), H3 care-plan/objective/task changes, and plan transitions.
- Scenario execution, patient assignment, leave request submission, IoT event submission, and other operational writes.

Their UI entry points were covered where listed above, but their execution is **blocked by the no-mutation scope** and remains untested. Leadership, Logistics Manager, and Technician-only GIS/logistics/device-monitoring screens were not available to the documented Head Nurse account and remain untested. The IoT patient simulator page itself was tested read-only.

## Migration 004 review

Migration 004 was inspected as text only and was not applied. Its exact DDL inventory and the H3 endpoint dependency map are in [`MIGRATION_004_READ_ONLY_REVIEW.md`](MIGRATION_004_READ_ONLY_REVIEW.md). The H3 workspace passing means only that the UI opens; it does not prove persistence because `persistence_available` is false.

## Artifacts

- Browser test: [`e2e/care-compass.spec.js`](e2e/care-compass.spec.js)
- Playwright JSON result: [`test-results/e2e-report.json`](test-results/e2e-report.json)
- Browser diagnostics: [`test-results/diagnostics.json`](test-results/diagnostics.json)
- Screenshots: [`test-results/screenshots/`](test-results/screenshots/)
- Dashboard failure screenshot: [`authenticates-with-documented-synthetic-demo-and-renders-dashboard.png`](test-results/screenshots/authenticates-with-documented-synthetic-demo-and-renders-dashboard.png)
- Patient navigation failure screenshot: [`patient-command-center-loads-and-offers-patient-records.png`](test-results/screenshots/patient-command-center-loads-and-offers-patient-records.png)
- Patient navigation failure context and trace: [`test-results/artifacts/care-compass-patient-comma-46b94--and-offers-patient-records/`](test-results/artifacts/care-compass-patient-comma-46b94--and-offers-patient-records/)

## Recommended fixes

1. Trace why the browser’s `/api/health` request exceeds four seconds while authenticated table reads complete, and make the database status and preview/live label reflect the same successful data-load result.
2. Profile dashboard payload size and React render time, then rerun the Patient Command Center click check after addressing any main-thread stall.
3. Keep H3 persistence checks read-only until migration 004 has received separate approval and is applied to an approved test database.
4. Add isolated role accounts and a disposable database before testing scenario, Logistics, Technician, or operational submission workflows.

## Follow-up investigation (2026-12-27)

The two failures above were investigated and code fixes were made. The dashboard's parallel health probe competed with nine table reads and nurse-leave reads for a 10-connection backend pool; successful table reads also failed to update the UI's database status. The dashboard now derives live status from its successful authenticated reads. The Patient Command Center click handler worked, but rendering 5,000 rows at once stalled the browser; the table now paginates at 100 rows.

Both affected checks passed in a focused Playwright run. A full 21-check rerun was attempted but interrupted before completion after a 180-second `beforeEach` timeout on Integrated Agents. The current `test-results/e2e-report.json` is stale from a sandbox-blocked attempt and must not be used as a final suite total. See [`HANDOVER_E2E_FIXES.md`](HANDOVER_E2E_FIXES.md) for evidence, current artifact locations, and teammate follow-up steps. No database data/schema or backend configuration was changed.
