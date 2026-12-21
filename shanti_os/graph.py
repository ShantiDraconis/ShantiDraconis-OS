"""Grafo bidirecional do fechamento: FINAL_ROOT → linhas → pontes/produtores/ligações → declarações Lean.

Fontes (todas do M-Core, lidas como estão, sem edição):
  atk-kernel/scripts/terminal_gates.json   linhas, portões terminais, raiz final
  atk-kernel/scripts/obligations.json      pontes (B*), produtores (O*), ligações (L*) e status registrado
  atk-kernel/ATK/**/*.lean                 índice sintático de declarações (arquivo e linha)
  atk-kernel/audits/auditoria_axiomas.tsv  auditoria de axiomas salva (não é reexecutada aqui)

O status de uma obrigação é o que o registro DIZ. Ele aparece sempre marcado como registro;
só o juiz (judge.py → universal_green.py do próprio M-Core) decide se uma linha fecha.
"""
import os
import re
from collections import defaultdict

from .io import load_json, read_lines
from . import states

DECL = re.compile(r"^\s*(?:@\[[^\]]*\]\s*)?(?:(?:private|protected|noncomputable|partial|unsafe|nonrec)\s+)*"
                  r"(theorem|lemma|def|abbrev|structure|inductive|class|instance|axiom|opaque)\s+([^\s:({\[]+)")
NS_OPEN = re.compile(r"^\s*(namespace|section)\s*([^\s]*)")
NS_END = re.compile(r"^\s*end\b\s*([^\s]*)")
IDENT = re.compile(r"(?<![\w.])([A-Z][A-Za-z0-9_']*(?:\.[A-Za-z0-9_']+)+)")
ALLOWED_AXIOMS = {"propext", "Classical.choice", "Quot.sound"}

def kind_label(oid):
    """Pelo prefixo do id: B = ponte, O = produtor, L = ligação."""
    return {"B": "ponte", "O": "produtor", "L": "ligação"}.get((oid or " ")[0], "obrigação")


def index_declarations(kernel):
    """{nome completo: (arquivo relativo ao kernel, linha, tipo)} por leitura sintática do Lean."""
    out = {}
    base = os.path.join(kernel, "ATK")
    files = [os.path.join(kernel, "ATK.lean")] if os.path.isfile(os.path.join(kernel, "ATK.lean")) else []
    for d, _, fs in os.walk(base):
        files += [os.path.join(d, f) for f in fs if f.endswith(".lean")]
    for path in sorted(files):
        stack, in_comment = [], 0
        rel = os.path.relpath(path, kernel)
        for n, line in enumerate(read_lines(path), 1):
            s = line
            if in_comment:
                in_comment += s.count("/-") - s.count("-/")
                continue
            if "/-" in s and "-/" not in s.split("/-", 1)[1]:
                in_comment = 1
                s = s.split("/-", 1)[0]
            m = NS_OPEN.match(s)
            if m:
                stack.append((m.group(1), m.group(2)))
                continue
            m = NS_END.match(s)
            if m and stack:
                stack.pop()
                continue
            m = DECL.match(s)
            if m:
                name = m.group(2)
                if name.startswith("_root_."):
                    full = name[len("_root_."):]
                else:
                    ns = ".".join(x for k, x in stack if k == "namespace" and x)
                    full = f"{ns}.{name}" if ns else name
                out.setdefault(full, (rel, n, m.group(1)))
    return out


def load_axiom_audit(kernel):
    path = os.path.join(kernel, "audits", "auditoria_axiomas.tsv")
    out = {}
    if os.path.isfile(path):
        for row in read_lines(path):
            parts = row.rstrip("\n").split("\t")
            if len(parts) >= 4:
                axs = [a.strip() for a in parts[3].strip("[]").split(",") if a.strip()]
                out[parts[2]] = {"kind": parts[0], "result": parts[1], "axioms": axs,
                                 "standard_only": set(axs) <= ALLOWED_AXIOMS}
    return out


class Graph:
    def __init__(self, source, registry=None):
        self.src = source
        self.reg = registry
        k = source.kernel
        self.gates = load_json(os.path.join(k, "scripts", "terminal_gates.json"))
        self.registry = load_json(os.path.join(k, "scripts", "obligations.json"))
        self.decls = index_declarations(k)
        self.audit = load_axiom_audit(k)
        self.nodes, self.down, self.up = {}, defaultdict(set), defaultdict(set)
        self._build()

    # ---- construção -------------------------------------------------------------------------
    def _edge(self, parent, child):
        self.down[parent].add(child)
        self.up[child].add(parent)

    def _decl_node(self, name):
        nid = "decl:" + name
        if nid not in self.nodes:
            where = self.decls.get(name)
            aud = self.audit.get(name)
            self.nodes[nid] = {
                "id": nid, "type": "declaracao", "name": name,
                "found": where is not None, "decl_kind": where[2] if where else None,
                "provenance": self.src.provenance("atk-kernel/" + where[0], where[1]) if where else None,
                "saved_audit": aud,
                "note": None if where else "declaração não encontrada no índice sintático de atk-kernel/ATK",
            }
        return nid

    def _idents(self, text):
        return [m for m in IDENT.findall(text or "") if m.startswith("ATK.") or m in self.decls]

    def _build(self):
        g = self.gates
        self.nodes["FINAL_ROOT"] = {"id": "FINAL_ROOT", "type": "raiz", "label": "FINAL_ROOT",
                                    "gate_file": g["final_root"]["gate_file"],
                                    "gate_theorem": g["final_root"]["gate_theorem"],
                                    "reduction": g["final_root"].get("reduction"),
                                    "provenance": self.src.provenance("atk-kernel/scripts/terminal_gates.json")}
        self.nodes["CLOSED_MATH"] = {"id": "CLOSED_MATH", "type": "portao", "label": "CLOSED_MATH",
                                     "gate_file": g["final_root"]["gate_file"],
                                     "gate_theorem": g["final_root"]["gate_theorem"],
                                     "gate_present": os.path.isfile(os.path.join(self.src.kernel, g["final_root"]["gate_file"]))}
        self._edge("FINAL_ROOT", "CLOSED_MATH")
        for name in ("ATK.FinalRootSpec.FINAL_ROOT", "ATK.FinalRootSpec.final_root_nonempty_iff"):
            if name in self.decls:
                self._edge("FINAL_ROOT", self._decl_node(name))
        fiel = g["universal_green_fiel"]
        self.nodes["VERDE_FIEL"] = {"id": "VERDE_FIEL", "type": "portao", "label": "Verde fiel (RH ∧ Beal)",
                                    "gate_file": fiel["gate_file"], "gate_theorem": fiel["gate_theorem"],
                                    "gate_present": os.path.isfile(os.path.join(self.src.kernel, fiel["gate_file"]))}
        for o in self.registry["obligations"]:
            nid = o["id"]
            self.nodes[nid] = {"id": nid, "type": "obrigacao", "kind": o.get("kind"),
                               "kind_label": kind_label(nid),
                               "problem": o.get("problem"), "lean": o.get("lean"),
                               "registered_status": o.get("status"), "ref": o.get("ref"),
                               "proof_theorem": o.get("proof_theorem"), "progress": o.get("progress"),
                               "human_review": o.get("revisao_humana"),
                               "provenance": self.src.provenance("atk-kernel/scripts/obligations.json")}
            st, why = states.obligation_state(o, self.audit.get(o.get("proof_theorem")))
            self.nodes[nid]["state"], self.nodes[nid]["state_reason"] = st, why
            self.nodes[nid]["state_source"] = "derivado pelo app (obligations.json + auditoria salva)"
            ro = ((self.reg or {}).get("data", {}).get("obrigacoes") or {}).get(nid)
            if ro and ro.get("estado") in states.STATES:
                est = ro["estado"]
                if est == "CLOSED_MATH":  # só o juiz dá CLOSED_MATH
                    est = "VERIFICATION_REQUIRED"
                fp = ro.get("falta_parametrizada") or {}
                self.nodes[nid].update({
                    "state": est, "vetor": ro.get("vetor"),
                    "state_reason": f"registro único {self.reg['data'].get('schema')} ({self.reg['origin']['ref']}, "
                                    f"blob {self.reg['origin']['blob'][:10]})",
                    "state_source": "registro único", "falta_parametrizada": fp,
                    "CertValid": ro.get("CertValid"), "tentativa_refutacao": ro.get("tentativa_refutacao")})
            for name in self._idents(o.get("lean")):
                self._edge(nid, self._decl_node(name))
            if o.get("proof_theorem"):
                self._edge(nid, self._decl_node(o["proof_theorem"]))
        for ln in g["lines"]:
            lid = "linha:" + ln["id"]
            gate_path = os.path.join(self.src.kernel, ln["gate_file"])
            self.nodes[lid] = {"id": lid, "type": "linha", "line": ln["id"], "problem": ln["problem"],
                               "statement": ln["statement"], "faithful": ln.get("faithful"),
                               "gate_file": ln["gate_file"], "gate_theorem": ln["gate_theorem"],
                               "gate_present": os.path.isfile(gate_path),
                               "gate_provenance": self.src.provenance("atk-kernel/" + ln["gate_file"])
                               if os.path.isfile(gate_path) else None,
                               "producer": ln.get("producer"),
                               "producer_equivalence": ln.get("producer_equivalence"),
                               "refutation_gate_file": ln.get("refutation_gate_file"),
                               "refutation_statement": ln.get("refutation_statement"),
                               "template": ln.get("template"), "producer_note": ln.get("producer_note")}
            self._edge("FINAL_ROOT", lid)
            if ln.get("faithful"):
                self._edge("VERDE_FIEL", lid)
            pieces = list(ln.get("bridges") or []) + list(ln.get("obligations") or [])
            if ln.get("linking"):
                pieces.append(ln["linking"])
            for sg in ln.get("subgates", []):
                pieces += list(sg.get("bridges", [])) + list(sg.get("obligations", []))
            for p in dict.fromkeys(pieces):
                if p not in self.nodes:
                    self.nodes[p] = {"id": p, "type": "obrigacao", "registered_status": "AUSENTE_DO_REGISTRO",
                                     "state": "PARAMETER_UNRESOLVED",
                                     "state_reason": "citado em terminal_gates.json mas ausente de obligations.json"}
                self._edge(lid, p)
            if ln.get("producer_equivalence"):
                self._edge(lid, self._decl_node(ln["producer_equivalence"]))

    # ---- consultas -------------------------------------------------------------------------
    def resolve(self, key):
        """Aceita id exato, 'RH', 'linha:RH', nome do problema ou nome Lean."""
        if not key:
            return None
        k = key.strip()
        for cand in (k, k.upper(), "linha:" + k.upper(), "decl:" + k):
            if cand in self.nodes:
                return cand
        low = k.lower().replace("linha:", "")
        aliases = {"riemann": "RH", "navier": "NS", "navier-stokes": "NS", "p vs np": "PNP", "pnp": "PNP",
                   "yang": "YM", "yang-mills": "YM", "yang–mills": "YM"}
        low = aliases.get(low, low).lower()
        for nid, n in self.nodes.items():
            if n["type"] == "linha" and (n["line"].lower() == low or (n["problem"] or "").lower().startswith(low)):
                return nid
        for nid, n in self.nodes.items():
            if n["type"] == "obrigacao" and nid.lower() == low:
                return nid
        return None

    def closure(self, nid, direction="down"):
        edges = self.down if direction == "down" else self.up
        seen, todo = [], [nid]
        while todo:
            x = todo.pop()
            for y in sorted(edges.get(x, ())):
                if y not in seen:
                    seen.append(y)
                    todo.append(y)
        return seen

    def node(self, nid):
        n = dict(self.nodes[nid])
        n["depends_on"] = sorted(self.down.get(nid, ()))
        n["used_by"] = sorted(self.up.get(nid, ()))
        return n

    def lines(self):
        return [self.nodes["linha:" + ln["id"]] for ln in self.gates["lines"]]

    def stats(self):
        kinds = defaultdict(int)
        for n in self.nodes.values():
            kinds[n["type"]] += 1
        missing = [n["name"] for n in self.nodes.values() if n["type"] == "declaracao" and not n["found"]]
        return {"nodes": len(self.nodes), "edges": sum(len(v) for v in self.down.values()),
                "by_type": dict(kinds), "lean_declarations_indexed": len(self.decls),
                "saved_axiom_audit_rows": len(self.audit), "declarations_not_found": sorted(missing)}

    def export(self):
        return {"nodes": [self.node(n) for n in sorted(self.nodes)],
                "source": self.src.describe(), "stats": self.stats()}
