"""Legacy CSV -> FHIR Patient mapper (shows a third, non-HL7 source system)."""
import csv
import io

REQUIRED = {"mrn", "first_name", "last_name", "dob", "sex"}


def csv_to_patients(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text.strip()))
    missing = REQUIRED - set(reader.fieldnames or [])
    if missing:
        raise ValueError(f"CSV missing columns: {', '.join(sorted(missing))}")
    patients = []
    for row in reader:
        p = {
            "resourceType": "Patient",
            "id": row["mrn"].strip(),
            "identifier": [{"system": "urn:legacy:mrn", "value": row["mrn"].strip()}],
            "name": [{"family": row["last_name"].strip(), "given": [row["first_name"].strip()]}],
            "gender": {"m": "male", "f": "female"}.get(row["sex"].strip().lower(), "unknown"),
            "birthDate": row["dob"].strip(),
        }
        if row.get("phone"):
            p["telecom"] = [{"system": "phone", "value": row["phone"].strip()}]
        patients.append(p)
    return patients
