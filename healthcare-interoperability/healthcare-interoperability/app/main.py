"""Healthcare Interoperability Hub - simple FHIR facade over HL7 v2 / CSV sources."""
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse

from .csv_import import csv_to_patients
from .hl7_parser import hl7_to_fhir, patient_to_adt
from .store import store

app = FastAPI(title="Healthcare Interoperability Hub", version="1.0.0")


@app.get("/health")
def health():
    return {"status": "ok", "patients": len(store.patients),
            "observations": len(store.observations)}


# ---------- Ingestion: legacy formats -> FHIR ----------
@app.post("/hl7/ingest")
async def ingest_hl7(request: Request):
    """Body: raw HL7 v2 ADT or ORU message (text/plain)."""
    text = (await request.body()).decode("utf-8", errors="replace")
    try:
        result = hl7_to_fhir(text)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    store.upsert_patient(result["patient"])
    for o in result["observations"]:
        store.upsert_observation(o)
    store.log("hl7", result["message_type"], result["patient"]["id"])
    return {"message_type": result["message_type"],
            "patient_id": result["patient"]["id"],
            "observations_stored": len(result["observations"])}


@app.post("/import/csv")
async def import_csv(request: Request):
    """Body: legacy CSV (mrn,first_name,last_name,dob,sex[,phone])."""
    text = (await request.body()).decode("utf-8", errors="replace")
    try:
        patients = csv_to_patients(text)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    for p in patients:
        store.upsert_patient(p)
    store.log("csv", "import", f"{len(patients)} patients")
    return {"patients_imported": len(patients)}


# ---------- FHIR-style REST API ----------
@app.post("/fhir/Patient", status_code=201)
def create_patient(resource: dict):
    if resource.get("resourceType") != "Patient" or not resource.get("id"):
        raise HTTPException(422, "Body must be a Patient resource with an id")
    store.log("fhir", "create", f"Patient/{resource['id']}")
    return store.upsert_patient(resource)


@app.get("/fhir/Patient/{pid}")
def read_patient(pid: str):
    if pid not in store.patients:
        raise HTTPException(404, "Patient not found")
    return store.patients[pid]


@app.get("/fhir/Patient")
def search_patients(family: str | None = None, gender: str | None = None):
    items = list(store.patients.values())
    if family:
        items = [p for p in items
                 if any(n.get("family", "").lower() == family.lower() for n in p.get("name", []))]
    if gender:
        items = [p for p in items if p.get("gender") == gender]
    return _bundle(items, "searchset")


@app.post("/fhir/Observation", status_code=201)
def create_observation(resource: dict):
    if resource.get("resourceType") != "Observation" or not resource.get("id"):
        raise HTTPException(422, "Body must be an Observation resource with an id")
    ref = resource.get("subject", {}).get("reference", "")
    if ref.replace("Patient/", "") not in store.patients:
        raise HTTPException(422, f"Unknown subject {ref}")
    return store.upsert_observation(resource)


@app.get("/fhir/Observation")
def search_observations(patient: str | None = None, code: str | None = None):
    items = store.observations_for(patient) if patient else list(store.observations.values())
    if code:
        items = [o for o in items
                 if any(c.get("code") == code for c in o["code"].get("coding", []))]
    return _bundle(items, "searchset")


@app.get("/fhir/Patient/{pid}/$everything")
def everything(pid: str):
    if pid not in store.patients:
        raise HTTPException(404, "Patient not found")
    return _bundle([store.patients[pid], *store.observations_for(pid)], "collection")


# ---------- Export: FHIR -> HL7 v2 ----------
@app.get("/export/hl7/{pid}", response_class=PlainTextResponse)
def export_hl7(pid: str):
    if pid not in store.patients:
        raise HTTPException(404, "Patient not found")
    return patient_to_adt(store.patients[pid])


@app.get("/audit")
def audit():
    return store.audit


def _bundle(resources: list[dict], btype: str) -> dict:
    return {"resourceType": "Bundle", "type": btype, "total": len(resources),
            "entry": [{"resource": r} for r in resources]}
