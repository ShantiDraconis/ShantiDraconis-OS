"""M-Core mínimo e falso para testes: duas linhas, um juiz de mentira cujo veredito o teste controla."""
import json
import os
import subprocess

JUDGE = '''
import json, os
def compute(root, **kw):
    v = json.load(open(os.path.join(root, "verdict.json")))
    lines = []
    for ln in json.load(open(os.path.join(root, "scripts", "terminal_gates.json")))["lines"]:
        ok = v.get(ln["id"], False)
        g = {"file": ln["gate_file"], "theorem": ln["gate_theorem"], "present": os.path.exists(os.path.join(root, ln["gate_file"])),
             "compiled": ok, "literal": ok, "certified": ok, "flags": [], "typed": ok, "ok": ok,
             "reason": "" if ok else "portão ausente (nenhuma prova sem hipóteses foi fornecida)", "axioms": [] if ok else None}
        lines.append({"id": ln["id"], "problem": ln["problem"], "faithful": ln["faithful"], "statement": ln["statement"],
                      "green": ok, "gate": g, "estado": "PROVADA" if ok else "ABERTA", "refutation_gate": None,
                      "bridges": [{"id": b, "status": "?"} for b in ln["bridges"]],
                      "obligations": [{"id": o, "status": "?"} for o in ln["obligations"]],
                      "producer": ln["producer"], "producer_equivalence": ln["producer_equivalence"],
                      "linking": None, "subgates": [], "full_rule": None})
    n = sum(l["green"] for l in lines)
    return {"summary": {"UNIVERSAL_GREEN": n == len(lines), "UNIVERSAL_GREEN_FIEL": False, "FINAL_ROOT": None,
                        "CLOSED_MATH": False, "LINES_GREEN": f"{n}/{len(lines)}", "RESOLVED": f"{n}/{len(lines)}",
                        "REFUTED": 0, "INCONSISTENT": 0, "BRIDGES_IN_KERNEL": "1/1", "PRODUCERS_OPEN": "1/1",
                        "LINKINGS_OPEN": "0/0", "SUBGATES_GREEN": "0/0"},
            "lines": lines, "fiel": {}, "final_root_gate": {}, "md": []}
'''

GATES = {
    "rule": "teste",
    "final_root": {"gate_file": "ATK/ClosedMathGate.lean", "gate_theorem": "ATK.ClosedMathGate.closed_math",
                   "reduction": "ATK.FinalRoot.raiz_de_produtores"},
    "universal_green_fiel": {"gate_file": "ATK/Terminal/VerdeFiel.lean", "gate_theorem": "ATK.Terminal.VerdeFiel.verde_fiel"},
    "lines": [
        {"id": "RH", "problem": "Riemann", "faithful": True, "statement": "RiemannHypothesis",
         "gate_file": "ATK/Terminal/RH.lean", "gate_theorem": "ATK.Terminal.RH.terminal", "bridges": ["B1"],
         "obligations": ["O1m"], "producer": "DN → 0", "producer_equivalence": "ATK.Teste.rh_iff", "linking": None,
         "template": "terminal-templates/RH.lean.tpl"},
        {"id": "BSD", "problem": "BSD", "faithful": False, "statement": "BSDFull modeloGenuino",
         "gate_file": "ATK/Terminal/BSD.lean", "gate_theorem": "ATK.Terminal.BSD.terminal", "bridges": ["B1"],
         "obligations": ["O6"], "producer": "RankOpen", "producer_equivalence": None, "linking": None},
    ]}

OBLIGATIONS = {"gate": {}, "snapshot": {}, "obligations": [
    {"id": "B1", "kind": "PONTE", "problem": "Riemann", "lean": "ATK.Teste.ponte", "status": "PROVADA_NO_KERNEL",
     "proof_theorem": "ATK.Teste.ponte_ok"},
    {"id": "O1m", "kind": "PRODUTOR", "problem": "Riemann", "lean": "ATK.Teste.produtor", "status": "CLOSED"},
    {"id": "O6", "kind": "PRODUTOR", "problem": "BSD", "lean": "ATK.Teste.posto", "status": "OPEN_MATH"},
]}

LEAN = """namespace ATK.Teste
/- comentário com theorem falso : True -/
def produtor : Prop := True
theorem ponte : True := trivial
theorem ponte_ok : True := trivial
theorem rh_iff : True ↔ True := Iff.rfl
end ATK.Teste
"""


def build(root, verdict=None, external_rh=False):
    k = os.path.join(root, "atk-kernel")
    for d in ("scripts", "ATK/Terminal", "audits", "terminal-templates"):
        os.makedirs(os.path.join(k, d), exist_ok=True)
    json.dump(GATES, open(os.path.join(k, "scripts", "terminal_gates.json"), "w"))
    json.dump(OBLIGATIONS, open(os.path.join(k, "scripts", "obligations.json"), "w"))
    open(os.path.join(k, "scripts", "universal_green.py"), "w").write(JUDGE)
    json.dump(verdict or {}, open(os.path.join(k, "verdict.json"), "w"))
    open(os.path.join(k, "ATK", "Teste.lean"), "w").write(LEAN)
    open(os.path.join(k, "ATK", "Terminal", "RH.lean"), "w").write(
        ("import Main\n" if external_rh else "") + "-- portão de teste\n")
    if external_rh:
        json.dump({"emitido_em": "2026-12-09T13:40:30+00:00", "lean_toolchain": "leanprover/lean4:v4.35.0",
                   "prova_externa": {"repo": "lsernau/grh-lean", "rev": "72fead102f663d5c7a407964a13dc0cf9d977207"},
                   "base_mcore": {"commit": "1fea7f585f27c0c7b271f8d111ac0a53cc17f398"},
                   "compilacao": {"etapa_B": {"resultado": "Build completed successfully"}, "erros": 0},
                   "axiomas_kernel": {"ATK.Terminal.RH.terminal": ["propext", "Classical.choice", "Quot.sound"]}},
                  open(os.path.join(k, "audits", "rh_portao_certificado.json"), "w"))
    open(os.path.join(k, "terminal-templates", "RH.lean.tpl"), "w").write("theorem terminal : RiemannHypothesis := by\n  sorry\n")
    open(os.path.join(k, "audits", "auditoria_axiomas.tsv"), "w").write("TEOREMA\tOK\tATK.Teste.ponte_ok\t[propext]\n")
    subprocess.run(["git", "init", "-q", root], check=True)
    subprocess.run(["git", "-C", root, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A"], check=True)
    subprocess.run(["git", "-C", root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "fixture"], check=True)
    return root
