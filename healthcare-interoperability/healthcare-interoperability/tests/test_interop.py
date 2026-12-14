from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app
from app.store import store

DATA = Path(__file__).parent.parent / "data"
client = TestClient(app)


def setup_function():
    store.clear()


def test_adt_creates_patient():
    r = client.post("/hl7/ingest", content=(DATA / "sample_adt.hl7").read_text())
    assert r.status_code == 200 and r.json()["patient_id"] == "MRN1001"
    p = client.get("/fhir/Patient/MRN1001").json()
    assert p["name"][0]["family"] == "Sharma"
    assert p["gender"] == "female" and p["birthDate"] == "1985-04-12"


def test_oru_creates_observations_with_loinc():
    client.post("/hl7/ingest", content=(DATA / "sample_oru.hl7").read_text())
    b = client.get("/fhir/Observation?patient=MRN1001&code=718-7").json()
    assert b["total"] == 1
    o = b["entry"][0]["resource"]
    assert o["valueQuantity"] == {"value": 10.8, "unit": "g/dL"}
    assert o["code"]["coding"][0]["system"] == "http://loinc.org"
    assert o["interpretation"][0]["coding"][0]["code"] == "L"


def test_csv_import_and_search():
    r = client.post("/import/csv", content=(DATA / "legacy_patients.csv").read_text())
    assert r.json()["patients_imported"] == 2
    assert client.get("/fhir/Patient?family=kumar").json()["total"] == 1


def test_everything_and_export():
    client.post("/hl7/ingest", content=(DATA / "sample_oru.hl7").read_text())
    assert client.get("/fhir/Patient/MRN1001/$everything").json()["total"] == 3
    hl7 = client.get("/export/hl7/MRN1001").text
    assert "PID|1||MRN1001" in hl7 and "ADT^A08" in hl7


def test_bad_input():
    assert client.post("/hl7/ingest", content="garbage").status_code == 422
    assert client.post("/import/csv", content="a,b\n1,2").status_code == 422
    assert client.get("/fhir/Patient/nope").status_code == 404
