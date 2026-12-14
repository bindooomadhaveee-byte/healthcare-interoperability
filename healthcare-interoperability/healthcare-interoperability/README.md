# Healthcare Interoperability Hub

A simple base project showing how disparate healthcare systems exchange data.
It ingests **HL7 v2** messages (ADT, ORU) and **legacy CSV**, normalises them to
**FHIR R4** resources, exposes a FHIR-style REST API, and can export back to HL7 v2.

```
 HL7 v2 (ADT/ORU) ─┐                       ┌─> FHIR REST API (Patient, Observation, $everything)
 Legacy CSV ───────┼─> Parser / Mapper ──> Store ─┤
 FHIR JSON (POST) ─┘                       └─> HL7 v2 ADT export
```

## Run
```bash
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```
Interactive docs: http://127.0.0.1:8000/docs

## Try it
```bash
curl -X POST localhost:8000/hl7/ingest --data-binary @data/sample_adt.hl7
curl -X POST localhost:8000/hl7/ingest --data-binary @data/sample_oru.hl7
curl -X POST localhost:8000/import/csv --data-binary @data/legacy_patients.csv
curl localhost:8000/fhir/Patient/MRN1001
curl "localhost:8000/fhir/Observation?patient=MRN1001"
curl 'localhost:8000/fhir/Patient/MRN1001/$everything'
curl localhost:8000/export/hl7/MRN1001
```

## Test
```bash
pytest -q
```

## Docker
```bash
docker build -t interop-hub . && docker run -p 8000:8000 interop-hub
```

## Structure
| Path | Purpose |
|---|---|
| `app/hl7_parser.py` | HL7 v2 parsing, HL7→FHIR mapping, FHIR→HL7 ADT |
| `app/csv_import.py` | Legacy CSV → FHIR Patient |
| `app/store.py` | In-memory store + audit log (replace with a DB) |
| `app/main.py` | FastAPI endpoints |
| `data/` | Sample HL7 and CSV files |
| `tests/` | pytest suite |

## Next steps
Add a database (PostgreSQL), authentication (OAuth2 / SMART on FHIR), MLLP listener
for live HL7 feeds, FHIR validation (e.g. `fhir.resources`), more segments (OBR, AL1, PV1),
and terminology mapping (LOINC/SNOMED).

> Educational base project. Not for real patient data without security/compliance work (HIPAA/DPDP).
