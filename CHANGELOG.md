# Changelog
## 1.0.0-rc4
- Security: bearer tokens are checked against the user table on every request (disabling a user / changing a role takes effect at once); admin endpoints `GET /api/auth/users`, `POST /api/auth/users/{u}/deactivate`.
- Reliability: jobs left running by a server restart are marked failed ("interrupted") at startup.
- Docs/tools: `docs/05_API_GUIDE.md` (examples for Members 2/3/4), `scripts/export_openapi.py` -> `docs/openapi.json`.
## 1.0.0-rc3
- NEW: `import-nifti` (NIfTI input with slope/intercept, orientation fix, blank-header and scaled-HU checks).
- NEW: clear error for enhanced multi-frame DICOM; shared `finalize_delivery` for both input types.
- NEW: Alembic scaffolding, `AUTO_CREATE_TABLES`, `TEST_DATABASE_URL`, docs/04_POSTGRES_AND_MIGRATIONS.md (to be run by the user).
## 1.0.0-rc2
- First real-machine run: pipeline + both validators PASS on synthetic DICOM (WSL, Python 3.10).
- Fixed API test fixtures (no module reloads; one app import, tables reset per test). Checker now shows all test failures.
## 1.0.0-rc1 (release candidate)
- CT pipeline: DICOM scan/validate/preserve, HU, RAS+ geometry (tilt/oblique handled), preprocessing, NIfTI + ct_metadata.json (Contract 1).
- Backend: patients, studies (+DICOM zip, radiology report upload), async processing jobs, model packages (Contract 3 validation), sessions/events (Contract 4), reports (JSON + PDF), staff login (scrypt + JWT), audit log, Stone table.
- 46 tests executable without extra libraries (pass); DICOM-file and API tests written, pending first run on a full install.
- `scripts/first_run_check.py` one-command environment + pipeline check.
## Known limits
- Not yet run: real pydicom/nibabel, FastAPI/SQLAlchemy backend, PostgreSQL, any real patient CT.
- No Alembic migrations (tables created with create_all). No Procedures/Results tables (results = reports).
- Encryption at rest is not implemented in code - see docs/02_DEPLOYMENT_AND_SECURITY.md.
