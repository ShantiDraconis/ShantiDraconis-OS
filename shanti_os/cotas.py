"""Cálculo numérico das cotas dos produtores, com saída reproduzível.

Usa os scripts numéricos do próprio M-Core (atk-kernel/numerics), só biblioteca padrão. Cada execução devolve
parâmetros, precisão, estimativa de erro, comparação com a tabela já gravada no M-Core e o SHA-256 da tabela
gerada. É EVIDÊNCIA NUMÉRICA: nenhuma cota numérica muda o estado de uma obrigação.

Cotas disponíveis:
  O1m  D_N de Nyman–Beurling / Báez-Duarte (RH ⟺ D_N → 0), por nb_gram.residuals (Vasyunin + Cholesky)
  B2   h⁻(ℚ(ζ_p)) e primos irregulares (Kummer), por classes_ciclotomicas.py hmenos
"""
import csv
import hashlib
import importlib.util
import io
import os
import subprocess
import sys
from decimal import Decimal, localcontext

from .io import read_text

NATUREZA = "evidência numérica; não é prova e não muda o estado de nenhuma obrigação"
LIMITS = {"O1m": {"nmax": 600, "prec": 120}, "B2": {"pmax": 400}}


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def available(source):
    num = os.path.join(source.kernel, "numerics")
    out = {}
    if os.path.isfile(os.path.join(num, "nb_gram.py")):
        out["O1m"] = {"descricao": "D_N de Nyman–Beurling/Báez-Duarte; RH ⟺ D_N → 0 (ATK.NecessidadeRH.rh_iff_DN)",
                      "parametros": {"nmax": "N máximo (até 600)", "prec": "dígitos decimais (até 120)"},
                      "script": "atk-kernel/numerics/nb_gram.py"}
    if os.path.isfile(os.path.join(num, "classes_ciclotomicas.py")):
        out["B2"] = {"descricao": "h⁻(ℚ(ζ_p)) exato e regularidade de p (Kummer), apoio à ponte B2 (Fermat)",
                     "parametros": {"pmax": "primo máximo (até 400)"},
                     "script": "atk-kernel/numerics/classes_ciclotomicas.py"}
    return out


def _dn(nb, nmax, prec):
    with localcontext() as ctx:
        ctx.prec = prec
        K = nb.Constants()
        rows = nb.residuals(nmax, K)
        c0 = 2 + K.gamma - (4 * K.pi).ln()
        out = [(n, d, d * Decimal(n + 2).ln()) for n, d, _ in rows]
    return out, c0


def cota_O1m(source, nmax=100, prec=40):
    nmax, prec = int(nmax), int(prec)
    if not (1 <= nmax <= LIMITS["O1m"]["nmax"]) or not (20 <= prec <= LIMITS["O1m"]["prec"]):
        raise ValueError(f"nmax em 1..{LIMITS['O1m']['nmax']} e prec em 20..{LIMITS['O1m']['prec']}")
    num = os.path.join(source.kernel, "numerics")
    sys.path.insert(0, num)
    try:
        nb = _load(os.path.join(num, "nb_gram.py"), "mcore_nb_gram")
    finally:
        sys.path.remove(num)
    rows, c0 = _dn(nb, nmax, prec)
    check, _ = _dn(nb, nmax, prec + 10)  # mesma conta com 10 dígitos a mais: estimativa do erro de arredondamento
    err = max(abs(a[1] - b[1]) for a, b in zip(rows, check))
    buf = io.StringIO()
    buf.write("N,D_N,D_N_log_N_plus_2\n")
    for n, d, dl in rows:
        buf.write(f"{n},{d},{dl}\n")
    table = buf.getvalue()
    ref_rel = "atk-kernel/numerics/dn_N1500_prec45.csv"
    ref = None
    if os.path.isfile(os.path.join(source.root, ref_rel)):
        with localcontext() as ctx:
            ctx.prec = 60
            stored = {int(r["N"]): Decimal(r["D_N"]) for r in csv.DictReader(io.StringIO(read_text(os.path.join(source.root, ref_rel))))}
            common = [n for n, _, _ in rows if n in stored]
            diff = max((abs(d - stored[n]) for n, d, _ in rows if n in stored), default=None)
        ref = {"file": source.provenance(ref_rel), "compared_N": len(common), "max_abs_diff": str(diff)}
    last = rows[-1]
    mono = all(rows[i + 1][1] <= rows[i][1] for i in range(len(rows) - 1))
    return {
        "cota": "O1m", "natureza": NATUREZA,
        "objeto": "D_N = inf_c ‖χ_(0,1] − Σ_{k≤N} c_k {1/(k t)}‖² em L²(0,∞)",
        "alvo_da_obrigacao": "Filter.Tendsto ATK.Conditional.Riemann.DN Filter.atTop (nhds 0)",
        "parametros": {"nmax": nmax, "prec_digitos": prec, "metodo": "Gram por Vasyunin, Cholesky incremental (nb_gram.residuals)"},
        "fonte": {"mcore_commit": source.commit, "script": source.provenance("atk-kernel/numerics/nb_gram.py")},
        "resultado": {"N": last[0], "D_N": str(last[1]), "D_N_log_N_plus_2": str(last[2]),
                      "C0_conjectural": str(c0), "D_N_monotona_nao_crescente": mono},
        "erro": {"estimativa_arredondamento": str(err), "como": f"máx |D_N(prec) − D_N(prec+10)| para N ≤ {nmax}"},
        "comparacao_tabela_gravada": ref,
        "tabela_sha256": _sha(table), "tabela_linhas": len(rows),
        "leitura": "Sob RH espera-se D_N·log N → C0 = 2 + γ − log 4π (Báez-Duarte et al.); valores finitos de N não "
                   "decidem o limite.",
        "amostra": [{"N": n, "D_N": str(d)} for n, d, _ in rows[-5:]],
    }


def cota_B2(source, pmax=100):
    pmax = int(pmax)
    if not 3 <= pmax <= LIMITS["B2"]["pmax"]:
        raise ValueError(f"pmax em 3..{LIMITS['B2']['pmax']}")
    script = os.path.join(source.kernel, "numerics", "classes_ciclotomicas.py")
    p = subprocess.run([sys.executable, "-I", "-B", script, "hmenos", str(pmax)], capture_output=True, text=True,
                       timeout=600, cwd=source.kernel)
    if p.returncode != 0:
        raise RuntimeError(p.stderr[-1500:])
    table = p.stdout
    rows = list(csv.DictReader(io.StringIO(table)))
    keys = list(rows[0].keys()) if rows else []
    irregular = [int(r["p"]) for r in rows if str(r.get("regular", "")).strip().lower() in ("nao", "não", "false")]
    ref_rel = "atk-kernel/numerics/hmenos_p300.csv"
    ref = None
    if os.path.isfile(os.path.join(source.root, ref_rel)):
        stored = read_text(os.path.join(source.root, ref_rel)).splitlines()
        mine = table.splitlines()
        n = min(len(stored), len(mine))
        ref = {"file": source.provenance(ref_rel), "compared_lines": n,
               "identical": stored[:n] == mine[:n]}
    return {"cota": "B2", "natureza": NATUREZA,
            "objeto": "h⁻(ℚ(ζ_p)) exato para primos ímpares p ≤ pmax; p regular ⟺ p ∤ h⁻",
            "parametros": {"pmax": pmax, "metodo": "determinante inteiro (Bareiss) em ℤ[x]/(x^((p−1)/2)+1)"},
            "fonte": {"mcore_commit": source.commit, "script": source.provenance("atk-kernel/numerics/classes_ciclotomicas.py")},
            "resultado": {"primos": len(rows), "colunas": keys, "irregulares": irregular},
            "erro": {"estimativa_arredondamento": "0", "como": "aritmética inteira exata"},
            "comparacao_tabela_gravada": ref, "tabela_sha256": _sha(table), "tabela_linhas": len(rows),
            "amostra": rows[-5:]}


def run(source, cota, **params):
    fn = {"O1m": cota_O1m, "B2": cota_B2}.get(cota)
    if fn is None:
        raise KeyError(f"cota desconhecida: {cota} (disponíveis: {', '.join(available(source))})")
    return fn(source, **params)
