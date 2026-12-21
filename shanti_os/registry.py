"""Registro único do M-Core (`registro/GLOBAL_STATE.json`, esquema mcore.registro.v1) como fonte dos estados.

Onde ler: o arquivo na cópia do M-Core; se não existir ali, a revisão git dada por MCORE_REGISTRO_REF
(ex.: a branch do PR que gerou o registro). O app não gera nem edita o registro.

`validate` confere, sem recompilar nada:
  * nenhum valor nulo e só os oito estados;
  * cada arquivo de entrada ainda tem o blob registrado (senão o registro está desatualizado);
  * cada evidência de kernel ainda corresponde à fonte auditada (sha256 atual do arquivo);
  * CLOSED_MATH só aparece se o juiz do M-Core aceitou.
"""
import hashlib
import json
import os
import subprocess

from .states import STATES
from .source import git_blob_sha

REL = "registro/GLOBAL_STATE.json"


def _git(root, *args):
    p = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, timeout=60)
    return p.stdout if p.returncode == 0 else None


def load(source, ref=None):
    ref = ref if ref is not None else os.environ.get("MCORE_REGISTRO_REF", "")
    path = os.path.join(source.root, REL)
    if not ref and os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {"data": data, "origin": {"ref": "árvore de trabalho", "commit": source.commit,
                                         "path": REL, "blob": git_blob_sha(path)}}
    if ref:
        text = _git(source.root, "show", f"{ref}:{REL}")
        if text:
            return {"data": json.loads(text),
                    "origin": {"ref": ref, "commit": (_git(source.root, "rev-parse", ref) or "").strip(),
                               "path": REL, "blob": (_git(source.root, "rev-parse", f"{ref}:{REL}") or "").strip()}}
    return None


def _nulls(obj, path="$"):
    if obj is None:
        return [path]
    if isinstance(obj, dict):
        return [p for k, v in obj.items() for p in _nulls(v, f"{path}.{k}")]
    if isinstance(obj, list):
        return [p for i, v in enumerate(obj) for p in _nulls(v, f"{path}[{i}]")]
    return []


def _states(obj, path="$"):
    bad = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "estado" and isinstance(v, str) and v not in STATES:
                bad.append(f"{path}.{k}={v}")
            bad += _states(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            bad += _states(v, f"{path}[{i}]")
    return bad


def _read(source, ref, rel):
    """Bytes do arquivo na mesma revisão de onde o registro veio (árvore de trabalho ou ref git)."""
    if ref and ref != "árvore de trabalho":
        p = subprocess.run(["git", "-C", source.root, "show", f"{ref}:{rel}"], capture_output=True, timeout=60)
        return p.stdout if p.returncode == 0 else None
    full = os.path.join(source.root, rel)
    if not os.path.isfile(full):
        return None
    with open(full, "rb") as f:
        return f.read()


def _blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def validate(source, reg, judged=None):
    d = reg["data"]
    nulls = _nulls(d)
    bad_states = _states(d)
    ref = reg["origin"]["ref"]
    inputs = []
    for name, e in (d.get("entradas") or {}).items():
        data = _read(source, ref, e["arquivo"])
        cur = _blob(data) if data is not None else "AUSENTE"
        inputs.append({"entrada": name, "arquivo": e["arquivo"], "blob_registrado": e["blob"], "blob_atual": cur,
                       "atual": cur == e["blob"]})
    evid, stale = 0, []
    for oid, o in (d.get("obrigacoes") or {}).items():
        for ev in o.get("evidencia_kernel") or []:
            evid += 1
            data = _read(source, ref, "atk-kernel/" + ev.get("arquivo", ""))
            cur = hashlib.sha256(data).hexdigest() if data is not None else "AUSENTE"
            if cur != ev.get("sha256_auditado"):
                stale.append({"obrigacao": oid, "teorema": ev.get("teorema"), "arquivo": ev.get("arquivo"),
                              "sha256_auditado": ev.get("sha256_auditado"), "sha256_agora": cur})
    stale_wt = None
    if ref and ref != "árvore de trabalho":  # o registro de outra revisão ainda vale para a cópia em uso?
        stale_wt = []
        for oid, o in (d.get("obrigacoes") or {}).items():
            for ev in o.get("evidencia_kernel") or []:
                data = _read(source, None, "atk-kernel/" + ev.get("arquivo", ""))
                cur = hashlib.sha256(data).hexdigest() if data is not None else "AUSENTE"
                if cur != ev.get("sha256_auditado"):
                    stale_wt.append({"obrigacao": oid, "teorema": ev.get("teorema"), "arquivo": ev.get("arquivo")})
    closed = [k for k, o in (d.get("obrigacoes") or {}).items() if o.get("estado") == "CLOSED_MATH"]
    closed += [f"linha:{k}" for k, l in (d.get("linhas") or {}).items() if l.get("estado") == "CLOSED_MATH"]
    if (d.get("FINAL_ROOT") or {}).get("estado") == "CLOSED_MATH":
        closed.append("FINAL_ROOT")
    judge_ok = set()
    if judged:
        judge_ok = {f"linha:{l['id']}" for l in judged["lines"] if l["estado_juiz"] == "PROVADA"}
        if judged["summary"]["FINAL_ROOT"].get("state") == "CLOSED_MATH":
            judge_ok.add("FINAL_ROOT")
    unbacked = [c for c in closed if c not in judge_ok]
    ok = not nulls and not bad_states and all(i["atual"] for i in inputs) and not stale and not unbacked
    return {"ok": ok, "conferido_contra": ref, "copia_em_uso": source.commit, "schema": d.get("schema"), "gerado_em": d.get("gerado_em"), "origem": reg["origin"],
            "valores_nulos": nulls[:50], "estados_invalidos": bad_states[:50],
            "entradas": inputs, "entradas_desatualizadas": [i["entrada"] for i in inputs if not i["atual"]],
            "evidencias_kernel": evid, "evidencias_com_fonte_alterada": stale,
            "closed_math_sem_juiz": unbacked,
            "evidencias_alteradas_na_copia_em_uso": stale_wt, "resumo": d.get("resumo")}


def load_cross_graph(source, ref=None):
    """Matriz 7×7 entre problemas (atk-kernel/mcnf/grafo.py): execuções/grafo-*.json mais recente, na cópia ou em
    MCORE_GRAFO_REF."""
    ref = ref if ref is not None else os.environ.get("MCORE_GRAFO_REF", "")
    folder = "atk-kernel/mcnf/execucoes"
    if ref:
        listing = _git(source.root, "ls-tree", "--name-only", f"{ref}:{folder}") or ""
        names = sorted(n for n in listing.split() if n.startswith("grafo-") and n.endswith(".json"))
        if not names:
            return None
        rel = f"{folder}/{names[-1]}"
        text = _git(source.root, "show", f"{ref}:{rel}")
        blob = (_git(source.root, "rev-parse", f"{ref}:{rel}") or "").strip()
        return {"data": json.loads(text), "origin": {"ref": ref, "path": rel, "blob": blob}} if text else None
    d = os.path.join(source.root, folder)
    names = sorted(n for n in os.listdir(d) if n.startswith("grafo-") and n.endswith(".json")) if os.path.isdir(d) else []
    if not names:
        return None
    rel = f"{folder}/{names[-1]}"
    with open(os.path.join(source.root, rel), encoding="utf-8") as f:
        data = json.load(f)
    return {"data": data, "origin": {"ref": "árvore de trabalho", "path": rel,
                                     "blob": git_blob_sha(os.path.join(source.root, rel))}}
