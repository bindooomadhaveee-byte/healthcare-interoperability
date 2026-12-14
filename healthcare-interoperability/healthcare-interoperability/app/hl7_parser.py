"""Minimal HL7 v2.x parser and HL7 -> FHIR (R4) mapper.

Supports ADT (patient admin) and ORU (lab results) messages:
  MSH, PID, OBR, OBX segments.
"""
import re
from datetime import datetime

SEX_MAP = {"M": "male", "F": "female", "O": "other", "U": "unknown", "A": "other"}
FLAG_MAP = {"H": "H", "L": "L", "N": "N", "HH": "HH", "LL": "LL", "A": "A"}


def parse_message(text: str) -> dict:
    """Split an HL7 v2 message into {segment_name: [fields_list, ...]}.

    Index into a field list equals the HL7 field number (f[3] == PID-3),
    including MSH where MSH-1 is the '|' separator.
    """
    segments: dict = {}
    for line in re.split(r"[\r\n]+", text.strip()):
        if not line:
            continue
        fields = line.split("|")
        if fields[0] == "MSH":
            fields.insert(1, "|")
        segments.setdefault(fields[0], []).append(fields)
    if "MSH" not in segments:
        raise ValueError("Not a valid HL7 v2 message: MSH segment missing")
    return segments


def get(fields: list, idx: int, comp: int | None = None, default: str = "") -> str:
    """Safely read field idx (and optional 1-based component)."""
    if idx >= len(fields):
        return default
    value = fields[idx]
    if comp is None:
        return value or default
    parts = value.split("^")
    return parts[comp - 1] if comp - 1 < len(parts) and parts[comp - 1] else default


def hl7_date(value: str) -> str | None:
    """yyyymmdd[HHMM[SS]] -> ISO 8601."""
    if not value:
        return None
    value = value.split("+")[0].split("-")[0]
    try:
        if len(value) >= 14:
            return datetime.strptime(value[:14], "%Y%m%d%H%M%S").isoformat()
        if len(value) >= 12:
            return datetime.strptime(value[:12], "%Y%m%d%H%M").isoformat()
        if len(value) >= 8:
            return datetime.strptime(value[:8], "%Y%m%d").date().isoformat()
    except ValueError:
        return None
    return None


def message_type(segments: dict) -> str:
    msh = segments["MSH"][0]
    return get(msh, 9, 1)  # e.g. ADT or ORU


def pid_to_patient(pid: list) -> dict:
    mrn = get(pid, 3, 1)
    if not mrn:
        raise ValueError("PID-3 (patient identifier) is required")
    patient = {
        "resourceType": "Patient",
        "id": mrn,
        "identifier": [{"system": "urn:hospital:mrn", "value": mrn}],
        "name": [{
            "family": get(pid, 5, 1),
            "given": [g for g in [get(pid, 5, 2), get(pid, 5, 3)] if g],
        }],
        "gender": SEX_MAP.get(get(pid, 8).upper(), "unknown"),
    }
    dob = hl7_date(get(pid, 7))
    if dob:
        patient["birthDate"] = dob
    phone = get(pid, 13, 1)
    if phone:
        patient["telecom"] = [{"system": "phone", "value": phone}]
    street, city, state, zip_ = (get(pid, 11, i) for i in (1, 3, 4, 5))
    if city or street:
        patient["address"] = [{"line": [street] if street else [], "city": city,
                               "state": state, "postalCode": zip_}]
    return patient


def obx_to_observation(obx: list, patient_id: str, index: int, obr: list | None = None) -> dict:
    code = get(obx, 3, 1)
    system_name = get(obx, 3, 3)
    coding = {"code": code, "display": get(obx, 3, 2)}
    if system_name == "LN":
        coding["system"] = "http://loinc.org"
    obs = {
        "resourceType": "Observation",
        "id": f"{patient_id}-{code}-{index}",
        "status": "final",
        "code": {"coding": [coding], "text": get(obx, 3, 2)},
        "subject": {"reference": f"Patient/{patient_id}"},
    }
    when = hl7_date(get(obx, 14)) or (hl7_date(get(obr, 7)) if obr else None)
    if when:
        obs["effectiveDateTime"] = when

    value, vtype, unit = get(obx, 5), get(obx, 2), get(obx, 6, 1)
    if vtype == "NM":
        try:
            q = {"value": float(value)}
            if unit:
                q["unit"] = unit
            obs["valueQuantity"] = q
        except ValueError:
            obs["valueString"] = value
    else:
        obs["valueString"] = value

    flag = FLAG_MAP.get(get(obx, 8).upper())
    if flag:
        obs["interpretation"] = [{"coding": [{
            "system": "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation",
            "code": flag}]}]
    ref = get(obx, 7)
    if ref and "-" in ref:
        lo, _, hi = ref.partition("-")
        try:
            obs["referenceRange"] = [{"low": {"value": float(lo)}, "high": {"value": float(hi)}}]
        except ValueError:
            obs["referenceRange"] = [{"text": ref}]
    return obs


def hl7_to_fhir(text: str) -> dict:
    """Convert an ADT/ORU message into {'patient': ..., 'observations': [...]}."""
    seg = parse_message(text)
    mtype = message_type(seg)
    if mtype not in ("ADT", "ORU"):
        raise ValueError(f"Unsupported message type '{mtype}' (supported: ADT, ORU)")
    if "PID" not in seg:
        raise ValueError("PID segment missing")
    patient = pid_to_patient(seg["PID"][0])
    obr = seg.get("OBR", [None])[0]
    observations = [
        obx_to_observation(obx, patient["id"], i + 1, obr)
        for i, obx in enumerate(seg.get("OBX", []))
    ]
    return {"message_type": mtype, "patient": patient, "observations": observations}


def patient_to_adt(patient: dict, sending_app: str = "INTEROP", event: str = "A08") -> str:
    """FHIR Patient -> HL7 v2 ADT message (FHIR -> HL7 direction)."""
    name = (patient.get("name") or [{}])[0]
    given = (name.get("given") or [""])
    sex = {v: k for k, v in SEX_MAP.items() if k in "MFU"}.get(patient.get("gender", ""), "U")
    dob = patient.get("birthDate", "").replace("-", "")
    ts = datetime.now().strftime("%Y%m%d%H%M%S")
    msh = f"MSH|^~\\&|{sending_app}|HUB|DEST|DEST|{ts}||ADT^{event}|{ts}|P|2.5"
    evn = f"EVN|{event}|{ts}"
    pid = (f"PID|1||{patient['id']}^^^MRN||{name.get('family','')}^{given[0]}"
           f"||{dob}|{sex}")
    return "\r".join([msh, evn, pid])
