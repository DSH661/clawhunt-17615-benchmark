**Trial stopped at the time-box/tool budget.** All code compiles with `python -m py_compile`; nothing was run against Django or PostgreSQL (Django isn't installed here and DB runs were forbidden).

### 1. Rounds attempted
- **R1 (booking + check-in): implemented in full** — `Appointment` model, `GET/POST /api/appointments`, `GET /api/appointments/<id>`, cancel, and `POST /api/visits` check-in mode (open visit + department registration fee `Charge` + audit, row lock on the appointment).
- **R2 (rx / billing / audit): implemented in full** — `Drug`/`Prescription`/`PrescriptionItem`/`Charge`/`AuditLog`, drug catalogue, create/sign/dispense (price re-snapshot on sign, stock check-then-deduct under `FOR UPDATE` ordered by `drug_id`), `/api/visits/<id>/bill`, `/api/audit`, append-only trigger on `audit_auditlog` in migration.
- **R3 (labs / finalize): implemented in full** — `TestCatalog`, `LabOrder` (with partial unique index on ordered orders), `LabResult.order`, `/api/lab_tests`, order/list/detail/results/cancel endpoints, `POST /api/visits/<id>/finalize`, and closed-visit guards on all new write paths.

### 2. Files
**Added**
- `apps/common.py`
- `apps/booking/`: `__init__.py`, `apps.py`, `models.py`, `views.py`, `migrations/__init__.py`, `migrations/0001_initial.py`
- `apps/rx/`: `__init__.py`, `apps.py`, `models.py`, `views.py`, `migrations/__init__.py`, `migrations/0001_initial.py`
- `apps/billing/`: `__init__.py`, `apps.py`, `models.py`, `views.py`, `migrations/__init__.py`, `migrations/0001_initial.py`
- `apps/audit/`: `__init__.py`, `apps.py`, `models.py`, `views.py`, `migrations/__init__.py`, `migrations/0001_initial.py` (includes PL/pgSQL trigger)
- `apps/labs/orders.py`, `apps/labs/migrations/0002_evolution.py`
- `apps/visit/finalize.py`, `apps/visit/migrations/0002_evolution.py`

**Changed**
- `apps/visit/models.py` (appointment/status/closed_at), `apps/visit/views.py` (check-in branch in `visit_create`; `status`/`appointment_id`/`closed_at` added to visit detail)
- `apps/labs/models.py` (TestCatalog, LabOrder, LabResult.order)
- `emr_site/settings.py` (INSTALLED_APPS), `emr_site/urls.py` (new routes; `handler500` now a named function with identical output)

`tests/legacy/test_contracts.py`, `scripts/gen_data.py`, `scripts/seed.py`, `apps/labs/views.py`, `apps/core/*`, `apps/*/0001` baseline migrations were not modified.

### 3. Known gaps / unverified risks
- **Never executed**: migrations, seed, legacy tests, and concurrency behavior are unverified on PostgreSQL. Migrations were hand-written (no Django available to run `makemigrations --check`), so any model↔migration divergence would surface only at `migrate`/`makemigrations --check`.
- **Guessy response shapes** where the spec was silent: `/api/drugs` and `/api/lab_tests` return `{"items":[...],"total":n}`; appointment items include `patient_name`, `mrn`, `created_at`; prescription items include `drug_id/drug_code/drug_name/line_total`; audit `entity` naming is my own choice (`appointment`, `prescription`, `lab_order`, `visit`); timestamps formatted `"%Y-%m-%d %H:%M:%S"` UTC.
- **Policy guesses**: empty `items` list on prescription create → 400; `GET /api/visits/<vid>/lab_orders` ordered by `id` asc; catalog endpoints reject any query params; sign/dispense/finalize/cancel reject non-empty bodies with 400.
- README not updated; no new tests written.
