"""Diário encadeado por hash (só acrescenta). Cada entrada guarda o hash da anterior, então qualquer
alteração no meio da cadeia aparece em `verify()`. Guarda execuções de programas, propostas e conversas."""
import datetime
import hashlib
import json
import os
import threading

from .io import read_text

GENESIS = "0" * 64


def _hash(entry):
    body = {k: entry[k] for k in ("seq", "at", "kind", "payload", "prev")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Journal:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)

    def entries(self):
        if not os.path.isfile(self.path):
            return []
        return [json.loads(l) for l in read_text(self.path).splitlines() if l.strip()]

    def append(self, kind, payload):
        with self.lock:
            es = self.entries()
            prev = es[-1]["hash"] if es else GENESIS
            e = {"seq": len(es) + 1,
                 "at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                 "kind": kind, "payload": payload, "prev": prev}
            e["hash"] = _hash(e)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
            return e

    def verify(self):
        prev = GENESIS
        for i, e in enumerate(self.entries(), 1):
            if e.get("seq") != i or e.get("prev") != prev or _hash(e) != e.get("hash"):
                return {"ok": False, "broken_at": i}
            prev = e["hash"]
        return {"ok": True, "length": len(self.entries()), "head": prev}

    def tail(self, n=50, kind=None):
        es = [e for e in self.entries() if kind is None or e["kind"] == kind]
        return es[-n:]
