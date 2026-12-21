"""O juiz é o do próprio M-Core. Este módulo só o chama e devolve o que ele disse.

- universal_green.compute (atk-kernel/scripts/universal_green.py): decide se cada linha, UNIVERSAL_GREEN e
  FINAL_ROOT fecham. Nada no Shanti OS marca uma linha como fechada por conta própria.
- convergencia.py (atk-kernel/mcnf/convergencia.py): vetores V/F/C/N de CLOSED_MATH e OPEN_MATH. Roda com um
  histórico temporário, então não escreve nada no M-Core.
"""
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import re
import tempfile

from .io import load_json
from . import states


def _load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# Mesma regra do M-Core (atk-kernel/mcnf/composicao.py, EXTERNO): imports de provas externas.
EXTERNAL_FALLBACK = re.compile(r"^import\s+(?:Main|Theorems\.|FLT|GRH)\b", re.M)


def external_rule(source):
    path = os.path.join(source.kernel, "mcnf", "composicao.py")
    if os.path.isfile(path):
        try:
            return _load_module(path, "mcore_composicao").EXTERNO, "atk-kernel/mcnf/composicao.py (EXTERNO)"
        except Exception:
            pass
    return EXTERNAL_FALLBACK, "regra local igual à de atk-kernel/mcnf/composicao.py"


def external_imports(source, gate_file):
    path = os.path.join(source.kernel, gate_file)
    if not os.path.isfile(path):
        return None
    rx, rule = external_rule(source)
    with open(path, encoding="utf-8", errors="replace") as f:
        found = [m.group(0) for m in rx.finditer(f.read())]
    return {"imports": found, "rule": rule} if found else None


def saved_gate_certificate(source, line_id, gate_theorem):
    """Certificado de compilação já salvo no M-Core (audits/<linha>_portao_certificado.json). Não recompila."""
    rel = f"atk-kernel/audits/{line_id.lower()}_portao_certificado.json"
    path = os.path.join(source.root, rel)
    if not os.path.isfile(path):
        return None
    c = load_json(path)
    comp = c.get("compilacao") or {}
    result = ((comp.get("etapa_B") or {}).get("resultado") or (comp.get("etapa_A") or {}).get("resultado"))
    return {"file": source.provenance(rel), "issued_at": c.get("emitido_em"), "lean": c.get("lean_toolchain"),
            "mathlib_rev": c.get("mathlib_rev"), "base_mcore": c.get("base_mcore"),
            "external_proof": c.get("prova_externa"), "build_result": result, "errors": comp.get("erros"),
            "gate_theorem_axioms": (c.get("axiomas_kernel") or {}).get(gate_theorem),
            "installer": c.get("instalador")}


def kernel_environment(source):
    rep = os.path.join(source.kernel, "reports")
    return {
        "lake": shutil.which("lake"), "lean": shutil.which("lean"),
        "reports_dir": os.path.isdir(rep),
        "file_status": os.path.isfile(os.path.join(rep, "file_status.txt")),
        "report_json": os.path.isfile(os.path.join(rep, "report.json")),
        "audit_logs": len([f for f in os.listdir(rep) if f.startswith("audit_")]) if os.path.isdir(rep) else 0,
    }


def _digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def run_universal_green(source):
    """Chama o portão. Sem saída de compilação (reports/), o portão responde 'não compilou' para tudo:
    isso significa que o kernel não rodou aqui, não que a matemática falhou."""
    env = kernel_environment(source)
    ug = _load_module(os.path.join(source.kernel, "scripts", "universal_green.py"), "mcore_universal_green")
    res = ug.compute(source.kernel)
    inputs = {k: source.provenance("atk-kernel/" + k) for k in
              ("scripts/terminal_gates.json", "scripts/obligations.json", "scripts/universal_green.py")}
    lines = []
    for ln in res["lines"]:
        g = ln["gate"]
        if ln["green"]:
            state, label = "FECHADA", "fechada pelo kernel (portão aceitou)"
        elif ln["estado"] == "REFUTADA":
            state, label = "REFUTADA", "refutada pelo kernel (portão de refutação aceitou)"
        elif ln["estado"] == "INCONSISTENTE":
            state, label = "INCONSISTENTE", "prova e refutação aceitas ao mesmo tempo"
        else:
            state, label = "ABERTA", g["reason"] or "aberta"
        if state == "ABERTA" and g["present"] and not env["file_status"]:
            label += " — o kernel não foi executado neste ambiente (sem atk-kernel/reports/file_status.txt)"
        lines.append({"id": ln["id"], "problem": ln["problem"], "statement": ln["statement"],
                      "state": state, "judge_label": label, "gate": g, "estado_juiz": ln["estado"],
                      "bridges": ln["bridges"], "obligations": ln["obligations"], "linking": ln["linking"],
                      "subgates": ln["subgates"], "producer": ln["producer"]})
    for l in lines:
        l["external_proof"] = external_imports(source, l["gate"]["file"])
        l["saved_kernel_evidence"] = saved_gate_certificate(source, l["id"], l["gate"]["theorem"])
        l["final_state"], l["final_state_reason"] = states.line_state(l)
        l["final_state_meaning"] = states.MEANING[l["final_state"]]
    summary = dict(res["summary"])
    gate_present = bool(res["final_root_gate"].get("present"))
    fr = states.final_root_state(summary, {l["id"]: l["final_state"] for l in lines}, gate_present)
    fr["lean"] = {"type": "ATK.FinalRootSpec.FINAL_ROOT", "exactness": "ATK.FinalRootSpec.final_root_nonempty_iff",
                  "file": "atk-kernel/ATK/FinalRootSpec.lean"}
    summary["FINAL_ROOT"] = fr  # nunca null: o estado da obrigação Nonempty (FINAL_ROOT S)
    out = {"judge": "atk-kernel/scripts/universal_green.py (M-Core)", "source": source.describe(),
           "kernel_environment": env, "inputs": inputs, "summary": summary, "lines": lines,
           "closed_math_gate_state": "VERIFICATION_REQUIRED" if gate_present and not res["final_root_gate"].get("ok")
           else "CLOSED_MATH" if res["final_root_gate"].get("ok") else "PROOF_REQUIRED",
           "final_root_gate": res["final_root_gate"], "fiel": res["fiel"], "certificate_issued_here": False}
    out["output_sha256"] = _digest({"summary": summary, "lines": [(l["id"], l["final_state"]) for l in lines]})
    return out


def run_convergence(source):
    script = os.path.join(source.kernel, "mcnf", "convergencia.py")
    if not os.path.isfile(script):
        return {"available": False, "reason": "atk-kernel/mcnf/convergencia.py ausente nesta revisão"}
    with tempfile.TemporaryDirectory() as tmp:
        hist = os.path.join(tmp, "historico.json")
        p = subprocess.run([sys.executable, "-I", "-B", script,
                            "--obrigacoes", os.path.join(source.kernel, "scripts", "obligations.json"),
                            "--portoes", os.path.join(source.kernel, "scripts", "terminal_gates.json"),
                            "--historico", hist], capture_output=True, text=True, timeout=120)
        line = next((l for l in p.stdout.splitlines() if l.startswith("SHANTI_CONVERGENCIA ")), None)
        if p.returncode != 0 or not line:
            return {"available": False, "reason": (p.stderr or p.stdout)[-2000:]}
        summary = json.loads(line.split(" ", 1)[1])
        detail = load_json(hist)
    return {"available": True, "script": "atk-kernel/mcnf/convergencia.py (M-Core)",
            "provenance": source.provenance("atk-kernel/mcnf/convergencia.py"),
            "summary": summary, "lines": detail.get("linhas", {}),
            "note": "Vetores calculados do status REGISTRADO em obligations.json; organizam e priorizam, não são prova."}
