"""Intégration API de bout en bout (SQLite temporaire, sans clés IA)."""
import importlib
import time

import pytest
from fastapi.testclient import TestClient

from tests.conftest import COROLLA, COROLLA_HV_FF, HILUX


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/t.db")
    monkeypatch.setenv("API_TOKENS", "tok-test")
    monkeypatch.setenv("STORAGE_DIR", str(tmp_path / "st"))
    monkeypatch.setenv("RESEARCH_CACHE_DIR", str(tmp_path / "rc"))
    for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "FIRECRAWL_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    import app.config, app.db.models, app.main
    importlib.reload(app.config); importlib.reload(app.db.models); importlib.reload(app.main)
    return TestClient(app.main.app, headers={"Authorization": "Bearer tok-test"})


def test_auth_required(client):
    from fastapi.testclient import TestClient as TC
    import app.main
    assert TC(app.main.app).get("/v1/cases").status_code == 401


def test_full_flow(client):
    cid = client.post("/v1/cases", json={"title": "Corolla HV"}).json()["id"]
    r = client.post(f"/v1/cases/{cid}/documents", files=[("files", ("ff.pdf", COROLLA_HV_FF.read_bytes(), "application/pdf"))])
    assert r.status_code == 200, r.text
    assert r.json()["documents"][0]["dtcs"] == ["P017200"]
    # même fichier → doublon ignoré ; autre véhicule → refus
    assert client.post(f"/v1/cases/{cid}/documents", files=[("files", ("ff.pdf", COROLLA_HV_FF.read_bytes(), "application/pdf"))]).json()["documents"][0]["status"] == "duplicate_ignored"
    assert client.post(f"/v1/cases/{cid}/documents", files=[("files", ("c.pdf", COROLLA.read_bytes(), "application/pdf"))]).status_code == 409
    prof = client.get(f"/v1/cases/{cid}/vehicle").json()
    assert prof["fields"]["engine_code"]["value"] == "8ZR-FXE"
    job = client.post(f"/v1/cases/{cid}/analyze", json={"mode": "approfondi"}).json()["job_id"]
    for _ in range(100):
        st = client.get(f"/v1/jobs/{job}").json()
        if st["status"] in ("done", "error"):
            break
        time.sleep(0.05)
    assert st["status"] == "done", st
    a = client.get(f"/v1/cases/{cid}/analysis").json()
    assert a["ai_status"] == "unavailable" and a["dtc_cards"][0]["original"] == "P017200"
    g = client.post(f"/v1/cases/{cid}/guided").json()
    step = g["next"]
    g2 = client.post(f"/v1/guided/{g['session']['id']}/steps/{step['id']}", json={"value": 3.1, "unit": "bar"}).json()
    assert g2["session"]["steps"][0]["outcome"] == "inconclusive"  # aucune référence sourcée
    for v in ("technique", "client"):
        pdf = client.get(f"/v1/cases/{cid}/report.pdf?version={v}")
        assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"
    assert client.post(f"/v1/cases/{cid}/chat", json={"question": "Quelle pression carburant ?"}).json()["answer"] is None
    assert client.delete(f"/v1/cases/{cid}").status_code == 200
    assert client.get(f"/v1/cases/{cid}").status_code == 404


def test_hilux_upload(client):
    cid = client.post("/v1/cases", json={}).json()["id"]
    r = client.post(f"/v1/cases/{cid}/documents", files=[("files", ("h.pdf", HILUX.read_bytes(), "application/pdf"))]).json()
    assert r["documents"][0]["live_data"] == 212
