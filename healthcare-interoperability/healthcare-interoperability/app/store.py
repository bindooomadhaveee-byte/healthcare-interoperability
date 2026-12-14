"""In-memory store. Swap for PostgreSQL / a FHIR server in production."""
from threading import Lock


class Store:
    def __init__(self):
        self.patients: dict[str, dict] = {}
        self.observations: dict[str, dict] = {}
        self.audit: list[dict] = []
        self._lock = Lock()

    def upsert_patient(self, p: dict) -> dict:
        with self._lock:
            self.patients[p["id"]] = p
        return p

    def upsert_observation(self, o: dict) -> dict:
        with self._lock:
            self.observations[o["id"]] = o
        return o

    def observations_for(self, patient_id: str) -> list[dict]:
        ref = f"Patient/{patient_id}"
        return [o for o in self.observations.values() if o["subject"]["reference"] == ref]

    def log(self, source: str, action: str, detail: str):
        self.audit.append({"source": source, "action": action, "detail": detail})

    def clear(self):
        with self._lock:
            self.patients.clear(); self.observations.clear(); self.audit.clear()


store = Store()
