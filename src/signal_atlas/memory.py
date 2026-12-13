"""In-memory audit adapter for local replay."""
from copy import deepcopy
from types import SimpleNamespace
from .domain import digest

class MemoryAudit:
    def __init__(self):
        self._runs = {}
        self._records = {}
        self._keys = set()

    def start_run(self, run_id, kind, config):
        if run_id in self._runs:
            return False
        self._runs[run_id] = SimpleNamespace(id=run_id, status="running", report=None)
        return True

    def runs(self):
        return list(self._runs.values())

    def record(self, run_id, kind, payload, key=None):
        ident = digest([run_id, kind, key if key is not None else payload])
        if ident not in self._keys:
            self._keys.add(ident)
            self._records.setdefault(run_id, []).append((kind, deepcopy(payload)))
        return ident

    def records(self, run_id, kind=None):
        return [deepcopy(data) for label, data in self._records[run_id] if kind is None or label == kind]

    def finish_run(self, run_id, report, status="complete"):
        run = self._runs[run_id]
        run.report, run.status = deepcopy(report), status

    def killed(self):
        return False
