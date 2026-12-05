# SurgiTwin API guide for Members 2, 3 and 4

Start the server: `uvicorn backend.app.main:app --reload` → interactive docs at `http://127.0.0.1:8000/docs`.
Machine-readable spec: `python scripts/export_openapi.py` → `docs/openapi.json`.
Auth: dev mode = none. With keys: header `X-API-Key: <key>`. With logins: `POST /api/auth/login` then `Authorization: Bearer <token>`.
All times are ISO-8601 **with timezone** (e.g. `2026-11-15T10:30:00+00:00`); a time without timezone is taken as UTC.
Positions are Unity world **metres**.

## Member 2 – hand over a model package
`POST /api/models` (multipart form): field `study_id`, file `file` = zip containing `metadata.json` + the `.glb` files
(at the zip root or inside one top-level folder). Rejected (422, with reasons) if: `metadata.json` is missing keys, a listed
`.glb` is missing, provenance is not one of `ai_generated | manually_corrected | threshold_derived | generic_supplement | not_visible_in_scan`,
or the package's `patient_id`/`study_id` do not match the study (wrong patient).
```bash
curl -F study_id=STUDY-001 -F file=@patient_model.zip http://127.0.0.1:8000/api/models
```
Stone measurements read by the backend (`structures[].measurements`): `volume_mm3` (used in reports), `max_diameter_mm`, `mean_hu`, `centroid_mm`, `parent_kidney`.

## Member 3 – load a patient in Unity
1. `GET /api/patients` → list pseudonymous patients. `GET /api/patients/ST-P001` → includes their studies (`status`, `model_status`).
2. `GET /api/models/by-study/STUDY-001` → `{model_id, files:[{name,bytes,url}], metadata, is_synthetic}`. **404 = no model yet** → show "model unavailable".
3. Download each file from `url` (e.g. `/api/models/MODEL-AB12CD34/files/kidney_right.glb`) and give the bytes to glTFast.
4. If `is_synthetic` is true, show a visible "TEST DATA" banner.
5. Start a run: `POST /api/sessions` `{"study_id":"STUDY-001","procedure":"RIRS"}` → `session_id`.
6. When finished: `POST /api/sessions/{id}/end?outcome=completed`, then `POST /api/reports` `{"session_id": "..."}` → `summary`;
   PDF at `GET /api/reports/{report_id}/pdf`.

**Unity JSON warning:** Unity's built-in `JsonUtility` cannot handle dictionaries (`event_parameters`) or nulls. Use
Newtonsoft JSON (package `com.unity.nuget.newtonsoft-json`) for requests and responses.

## Member 4 – send simulation events
`POST /api/sessions/{session_id}/events` with ONE event object or a LIST (≤1000). **Batch** – do not send one request per frame.
```json
{
  "event_type": "laser_activation",
  "timestamp": "2026-11-15T10:30:00+00:00",
  "instrument_id": "LASER-001",
  "position": [0.01, -0.02, 0.15],
  "event_parameters": {"configured_energy_j": 1.0, "frequency_hz": 10}
}
```
Allowed `event_type`: instrument_insertion, instrument_withdrawal, instrument_rotation, tip_articulation, collision,
laser_activation, laser_deactivation, fragment_generation, basket_opening, basket_closing, fragment_capture, fragment_retrieval.
Anything else → 422. Events are accepted only while the session is `active` (after `/end` → 409).

Parameter names the **report** understands (please confirm or tell me what you prefer):
| event | parameters |
|---|---|
| laser_activation | `configured_energy_j` |
| laser_deactivation | `pulse_count`, `delivered_energy_j` |
| fragment_generation | `fragment_id`, `volume_mm3`, `parent_id` (when a fragment splits) |
| fragment_retrieval | `fragment_id`, `volume_mm3` |

Report metrics are descriptive counts/sums only – not clinical outcomes or skill scores.

## Common errors
`401` no/invalid credentials · `403` role not allowed · `404` unknown id · `409` wrong state (e.g. events to an ended session) ·
`413` upload too large · `422` invalid body (the response lists which field and why).
