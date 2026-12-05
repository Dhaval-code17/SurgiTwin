"""API tests (FastAPI TestClient). Needs fastapi, httpx, sqlalchemy, pydantic (skipped otherwise)."""
import io
import json
import os
import tempfile
import zipfile

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("sqlalchemy")


# Env must be set BEFORE backend.app is first imported (engine/paths are read at import time).
_TMP = tempfile.mkdtemp(prefix="stw_api_")
# set TEST_DATABASE_URL to run these tests on PostgreSQL (use a DEDICATED empty test database: tables are dropped!)
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_TMP}/api.db"
os.environ["STORAGE_ROOT"] = f"{_TMP}/studies"
for _k in ("API_KEYS", "REQUIRE_AUTH", "ADMIN_USERNAME", "ADMIN_PASSWORD"):
    os.environ.pop(_k, None)


@pytest.fixture
def make_client(tmp_path, monkeypatch):
    """App is imported once; each test gets empty tables, its own storage dir, and chosen auth settings."""
    from fastapi.testclient import TestClient
    from backend.app import config, database, main
    monkeypatch.setattr(config, "STORAGE_ROOT", (tmp_path / "studies").resolve())
    database.Base.metadata.drop_all(database.engine)
    database.Base.metadata.create_all(database.engine)

    def make(api_keys=None, require_auth=False, admin=None):
        monkeypatch.setattr(config, "API_KEYS", api_keys or {})
        monkeypatch.setattr(config, "DEV_MODE", not api_keys and not require_auth)
        monkeypatch.setattr(config, "ADMIN_USERNAME", admin[0] if admin else None)
        monkeypatch.setattr(config, "ADMIN_PASSWORD", admin[1] if admin else None)
        return TestClient(main.app)
    return make


@pytest.fixture
def client(make_client):
    with make_client() as c:       # dev mode (no auth)
        yield c


def mk_patient_study(c, pid="ST-P001", sid="STUDY-001"):
    assert c.post("/api/patients", json={"patient_id": pid}).status_code == 201
    r = c.post("/api/studies", json={"patient_id": pid, "study_id": sid, "scan_date": "2026-10-20"})
    assert r.status_code == 201, r.text
    return r.json()


def pkg_zip(patient="ST-P001", study="STUDY-001", with_file=True, bad_prov=False):
    meta = {"schema_version": "1.0", "is_synthetic": True, "patient_id": patient, "study_id": study,
            "coordinate_system": {}, "source_ct": {}, "limitations": ["x"],
            "structures": [{"id": "stone_001", "type": "stone", "file": "stone_001.glb",
                            "provenance": "bogus" if bad_prov else "threshold_derived", "validated": False,
                            "measurements": {"volume_mm3": 268.0}, "mesh_stats": {}}]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("patient_model/metadata.json", json.dumps(meta))
        if with_file:
            z.writestr("patient_model/stone_001.glb", b"glTF-fake")
    return buf.getvalue()


def test_patient_pseudonymisation_and_phi_rejected(client):
    assert client.post("/api/patients", json={"name": "John Doe"}).status_code == 422      # extra field forbidden
    assert client.post("/api/patients", json={"patient_id": "John Doe"}).status_code == 422
    r = client.post("/api/patients", json={"age_years": 54, "sex": "male"})
    assert r.status_code == 201 and r.json()["patient_id"].startswith("ST-P")
    assert client.post("/api/patients", json={"patient_id": r.json()["patient_id"]}).status_code == 409
    assert client.get("/api/patients").status_code == 200
    assert client.get("/api/patients/ST-NOPE").status_code == 404


def test_study_validation_and_path_traversal_ids(client):
    mk_patient_study(client)
    assert client.post("/api/studies", json={"patient_id": "ST-P001", "study_id": "../../etc"}).status_code == 422
    assert client.post("/api/studies", json={"patient_id": "ST-NOPE"}).status_code == 404
    assert client.post("/api/studies", json={"patient_id": "ST-P001", "study_id": "STUDY-001"}).status_code == 409
    assert client.get("/api/studies/STUDY-001").json()["model_status"] == "pending"


def test_process_requires_upload_and_rejects_zipslip(client):
    mk_patient_study(client)
    assert client.post("/api/process", json={"study_id": "STUDY-001"}).status_code == 409
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("../evil.dcm", b"x")
    r = client.post("/api/studies/STUDY-001/upload", files={"file": ("a.zip", buf.getvalue())})
    assert r.status_code == 400
    assert client.post("/api/studies/STUDY-001/upload", files={"file": ("a.zip", b"notazip")}).status_code == 400


def test_model_package_validation_and_download(client):
    mk_patient_study(client)
    ok = client.post("/api/models", data={"study_id": "STUDY-001"}, files={"file": ("m.zip", pkg_zip())})
    assert ok.status_code == 201, ok.text
    mid = ok.json()["model_id"]
    assert ok.json()["is_synthetic"] is True
    assert client.get("/api/studies/STUDY-001").json()["model_status"] == "ready"
    f = client.get(f"/api/models/{mid}/files/stone_001.glb")
    assert f.status_code == 200 and f.content == b"glTF-fake"
    assert client.get(f"/api/models/{mid}/files/secret.txt").status_code == 400
    assert client.get(f"/api/models/by-study/STUDY-001").json()["model_id"] == mid
    # wrong patient / missing file / bad provenance -> 422 and nothing registered
    mk_patient_study(client, "ST-P002", "STUDY-002")
    r = client.post("/api/models", data={"study_id": "STUDY-002"}, files={"file": ("m.zip", pkg_zip())})
    assert r.status_code == 422 and "wrong patient" in json.dumps(r.json())
    assert client.post("/api/models", data={"study_id": "STUDY-001"},
                       files={"file": ("m.zip", pkg_zip(with_file=False))}).status_code == 422
    assert client.post("/api/models", data={"study_id": "STUDY-001"},
                       files={"file": ("m.zip", pkg_zip(bad_prov=True))}).status_code == 422
    assert client.get("/api/models/by-study/STUDY-002").status_code == 404


def test_session_events_report_flow(client):
    mk_patient_study(client)
    client.post("/api/models", data={"study_id": "STUDY-001"}, files={"file": ("m.zip", pkg_zip())})
    s = client.post("/api/sessions", json={"study_id": "STUDY-001", "procedure": "RIRS"})
    assert s.status_code == 201
    sid = s.json()["session_id"]
    assert s.json()["model_id"] is not None
    ev = lambda t, ts, **kw: {"event_type": t, "timestamp": ts, "instrument_id": "I1", "position": [0, 0, 0],
                              "event_parameters": kw}
    batch = [ev("laser_activation", "2026-11-15T10:30:00", configured_energy_j=1.0),
             ev("laser_deactivation", "2026-11-15T10:30:05+00:00", pulse_count=20, delivered_energy_j=19.0),
             ev("collision", "2026-11-15T16:00:06+05:30"),   # = 10:30:06 UTC -> offsets must be honoured
             ev("fragment_generation", "2026-11-15T10:30:07", fragment_id="F1", volume_mm3=50.0)]
    assert client.post(f"/api/sessions/{sid}/events", json=batch).json()["accepted"] == 4
    assert client.post(f"/api/sessions/{sid}/events", json=ev("not_a_type", "2026-11-15T10:31:00")).status_code == 422
    assert client.post(f"/api/sessions/{sid}/events", json={**ev("collision", "2026-11-15T10:31:00"),
                                                           "session_id": "SESSION-OTHER"}).status_code == 422
    assert client.post(f"/api/sessions/{sid}/events", json=ev("collision", "2026-11-15T10:31:00")).status_code == 201
    evs = client.get(f"/api/sessions/{sid}/events").json()
    assert len(evs) == 5 and [e["event_type"] for e in evs][2] == "collision"   # sorted by UTC time
    assert client.post(f"/api/sessions/{sid}/end").json()["status"] == "completed"
    assert client.post(f"/api/sessions/{sid}/events", json=ev("collision", "2026-11-15T10:32:00")).status_code == 409
    rep = client.post("/api/reports", json={"session_id": sid})
    assert rep.status_code == 201
    m = rep.json()["summary"]
    assert m["collision_count"] == 2 and m["laser_pulse_count"] == 20 and m["initial_stone_volume_mm3"] == 268.0
    assert m["residual_fragment_volume_mm3"] == 50.0 and "SYNTHETIC" in m["data_warning"]
    assert client.get(f"/api/reports/{rep.json()['report_id']}").status_code == 200


def test_auth_roles(make_client):
    with make_client(api_keys={"svc": "service", "doc": "doctor"}) as c:
        assert c.get("/api/patients").status_code == 401
        assert c.post("/api/patients", json={}, headers={"X-API-Key": "doc"}).status_code == 403   # doctor can't register
        assert c.post("/api/patients", json={}, headers={"X-API-Key": "svc"}).status_code == 201
        assert c.get("/api/patients", headers={"X-API-Key": "doc"}).status_code == 200
        assert c.get("/api/health").status_code == 200


def test_login_token_flow_and_pdf(make_client):
    with make_client(require_auth=True, admin=("root", "a-long-admin-password")) as c:
        assert c.get("/api/patients").status_code == 401
        assert c.post("/api/auth/login", json={"username": "root", "password": "wrong"}).status_code == 401
        tok = c.post("/api/auth/login", json={"username": "root", "password": "a-long-admin-password"}).json()["access_token"]
        H = {"Authorization": f"Bearer {tok}"}
        assert c.get("/api/auth/me", headers=H).json()["role"] == "admin"
        assert c.post("/api/auth/users", headers=H, json={"username": "dr_a", "password": "short", "role": "doctor"}).status_code == 422
        assert c.post("/api/auth/users", headers=H, json={"username": "dr_a", "password": "doctor-password-1", "role": "doctor"}).status_code == 201
        dtok = c.post("/api/auth/login", json={"username": "dr_a", "password": "doctor-password-1"}).json()["access_token"]
        assert c.get("/api/patients", headers={"Authorization": f"Bearer {dtok}"}).status_code == 200
        assert c.post("/api/patients", json={}, headers={"Authorization": f"Bearer {dtok}"}).status_code == 403
        assert c.post("/api/auth/users", headers={"Authorization": f"Bearer {dtok}"},
                      json={"username": "x_user", "password": "doctor-password-1", "role": "admin"}).status_code == 403
        c.post("/api/patients", json={"patient_id": "ST-P001"}, headers=H)
        c.post("/api/studies", json={"patient_id": "ST-P001", "study_id": "STUDY-001"}, headers=H)
        sid = c.post("/api/sessions", json={"study_id": "STUDY-001"}, headers=H).json()["session_id"]
        rid = c.post("/api/reports", json={"session_id": sid}, headers=H).json()["report_id"]
        pdf = c.get(f"/api/reports/{rid}/pdf", headers=H)
        assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"


def test_radiology_report_upload(client):
    mk_patient_study(client)
    r = client.post("/api/studies/STUDY-001/radiology-report", files={"file": ("r.txt", "Left renal calculus 8 mm".encode())})
    assert r.status_code == 200 and "calculus" in r.json()["radiology_report"]
    r = client.post("/api/studies/STUDY-001/radiology-report", files={"file": ("r.pdf", b"%PDF-1.4 fake")})
    assert r.status_code == 200 and r.json()["radiology_report_file"].endswith("radiology.pdf")
    assert client.post("/api/studies/STUDY-001/radiology-report", files={"file": ("x.bin", b"\xff\xfe\x00\x80")}).status_code == 415


def test_disabled_user_loses_access_immediately(make_client):
    with make_client(require_auth=True, admin=("root", "a-long-admin-password")) as c:
        tok = c.post("/api/auth/login", json={"username": "root", "password": "a-long-admin-password"}).json()["access_token"]
        H = {"Authorization": f"Bearer {tok}"}
        c.post("/api/auth/users", headers=H, json={"username": "dr_b", "password": "doctor-password-2", "role": "doctor"})
        dtok = c.post("/api/auth/login", json={"username": "dr_b", "password": "doctor-password-2"}).json()["access_token"]
        DH = {"Authorization": f"Bearer {dtok}"}
        assert c.get("/api/patients", headers=DH).status_code == 200
        assert {u["username"] for u in c.get("/api/auth/users", headers=H).json()} == {"root", "dr_b"}
        assert c.get("/api/auth/users", headers=DH).status_code == 403                    # admin only
        assert c.post("/api/auth/users/root/deactivate", headers=H).status_code == 409    # not yourself
        assert c.post("/api/auth/users/dr_b/deactivate", headers=H).status_code == 200
        assert c.get("/api/patients", headers=DH).status_code == 401                      # old token now useless
        assert c.post("/api/auth/login", json={"username": "dr_b", "password": "doctor-password-2"}).status_code == 401


def test_interrupted_jobs_are_marked_failed(client):
    mk_patient_study(client)
    from backend.app import models
    from backend.app.database import SessionLocal
    from backend.app.routers.processing import mark_interrupted_jobs
    with SessionLocal() as db:
        st = db.query(models.Study).filter_by(study_id="STUDY-001").one()
        st.status = "processing"
        db.add(models.ProcessingJob(job_id="JOB-X", study_pk=st.id, status="running", options={}))
        db.commit()
        assert mark_interrupted_jobs(db) == 1
    j = client.get("/api/process/JOB-X").json()
    assert j["status"] == "failed" and j["error_code"] == "interrupted"
    assert client.get("/api/studies/STUDY-001").json()["status"] == "failed"
