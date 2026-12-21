"""O "sistema operacional": programas registrados que rodam a lógica do M-Core como processos.

Cada execução vira um processo com pid, entradas (commit do M-Core), saída e hash da saída, e é gravada no
diário encadeado. Os programas só leem o M-Core; nenhum muda status, emite certificado ou escreve no repo.
"""
import datetime
import hashlib
import json
import os
import re
import threading
import time

from . import judge
from .graph import Graph
from .io import read_text
from . import cotas, registry, states
from .journal import Journal
from .logica import Algebra



def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


class ShantiOS:
    def __init__(self, source, data_dir):
        self.src = source
        self.journal = Journal(os.path.join(data_dir, "journal.jsonl"))
        self.proc, self.lock, self._pid = [], threading.Lock(), 0
        self._graph, self._judge, self._conv, self._alg = None, None, None, None
        self.registry = registry.load(source)
        self.programs = {
            "juiz": (self.p_judge, "Roda o portão universal_green.py do M-Core (único juiz) e devolve o estado das 7 linhas."),
            "convergencia": (self.p_convergence, "Vetores V/F/C/N de CLOSED_MATH/OPEN_MATH pelo convergencia.py do M-Core."),
            "grafo": (self.p_graph, "Estatísticas do grafo bidirecional (raiz, linhas, obrigações, declarações)."),
            "no": (self.p_node, "Detalhe de um nó com proveniência e dependências diretas e transitivas. Arg: id."),
            "rota": (self.p_route, "O que falta entre um alvo e o fechamento, peça por peça. Arg: alvo (FINAL_ROOT, RH, O3...)."),
            "censo": (self.p_census, "Censo sintático do Lean em atk-kernel/ATK: arquivos, declarações, sorry, axiom."),
            "kernel": (self.p_kernel, "Mostra se o kernel Lean (lake/lean) e a saída de compilação estão disponíveis aqui."),
            "diario": (self.p_journal, "Verifica a cadeia de hash do diário e lista as últimas entradas."),
            "validar": (self.p_validate, "Valida o registro único do M-Core: sem nulos, entradas atuais, evidências de kernel ainda válidas, CLOSED_MATH só pelo juiz."),
            "agente": (self.p_agent, "Roda o agente Shanti Draconis (composição de rotas, composicao.py) sobre repositórios git locais. Arg: repos (lista de caminhos .git)."),
            "cota": (self.p_cota, "Cálculo numérico reproduzível de uma cota (evidência, não prova). Args: cota (O1m, B2) e parâmetros (nmax, prec | pmax)."),
            "eixos": (self.p_axes, "Estado global como 7 eixos (V, F, C, N), um por problema, no produto de bireticulados; acoplamento só por arestas cruzadas provadas."),
            "logica": (self.p_logic, "Avalia na álgebra do indeterminado: expressão de estados (ex.: 0/0, 0*inf) ou proposição V/F/C/N (ex.: O1m ∧ B1). Arg: expr."),
        }

    # ---- infraestrutura ---------------------------------------------------------------------
    @property
    def graph(self):
        if self._graph is None:
            self._graph = Graph(self.src, self.registry)
        return self._graph

    def judged(self):
        if self._judge is None:
            j = judge.run_universal_green(self.src)
            reg = (self.registry or {}).get("data") or {}
            for l in j["lines"]:
                rl = (reg.get("linhas") or {}).get(l["id"])
                if rl and rl.get("estado") in states.STATES:
                    est = rl["estado"]
                    if est == "CLOSED_MATH" and l["estado_juiz"] != "PROVADA":
                        est = "VERIFICATION_REQUIRED"
                    comp = rl.get("composicao") or {}
                    extra = []
                    if comp.get("fecha_so_com_prova_externa"):
                        extra.append("a composição só fecha com prova externa")
                    if rl.get("residual"):
                        extra.append("residual " + ", ".join(rl["residual"]))
                    l["final_state"], l["final_state_source"] = est, "registro único"
                    l["final_state_reason"] = "; ".join(extra + [f"leitura do app: {l['final_state_reason']}"])
                    l["vetor"] = rl.get("vetor_logico")
                else:
                    l["final_state_source"] = "derivado pelo app"
            rf = reg.get("FINAL_ROOT")
            if rf and rf.get("estado") in states.STATES:
                fr = j["summary"]["FINAL_ROOT"]
                est = rf["estado"] if rf["estado"] != "CLOSED_MATH" or fr["state"] == "CLOSED_MATH" else "WITNESS_REQUIRED"
                fr.update({"state": est, "source": "registro único", "objetivo": rf.get("objetivo"),
                           "tipo": rf.get("tipo"), "condicoes_VERIFIED_INDEX": rf.get("condicoes_VERIFIED_INDEX"),
                           "vetor": rf.get("vetor"),
                           "text": (rf.get("objetivo") or "Nonempty (FINAL_ROOT S)") + "; "
                                   + ", ".join(f"{k}: {v.get('estado')}" for k, v in (rf.get("condicoes_VERIFIED_INDEX") or {}).items())})
            for l in j["lines"]:
                for piece in l["bridges"] + l["obligations"] + ([l["linking"]] if l["linking"] else []):
                    n = self.graph.nodes.get(piece["id"], {})
                    piece["state"] = n.get("state", "PARAMETER_UNRESOLVED")
            self._judge = j
        return self._judge

    def run(self, program, args=None, record=True):
        if program not in self.programs:
            raise KeyError(f"programa desconhecido: {program}")
        args = args or {}
        with self.lock:
            self._pid += 1
            pid = self._pid
        p = {"pid": pid, "program": program, "args": args, "started": _now(), "status": "rodando",
             "mcore_commit": self.src.commit}
        self.proc.append(p)
        t0 = time.time()
        try:
            out = self.programs[program][0](**args)
            p["status"] = "ok"
        except Exception as e:  # o erro vira saída do processo, não derruba o sistema
            out = {"error": f"{type(e).__name__}: {e}"}
            p["status"] = "erro"
        p["finished"], p["seconds"] = _now(), round(time.time() - t0, 3)
        p["output_sha256"] = _sha(out)
        if record:
            self.journal.append("execucao", {k: p[k] for k in
                                             ("pid", "program", "args", "status", "mcore_commit", "output_sha256")})
        self.proc = self.proc[-200:]
        return {"process": p, "output": out}

    # ---- programas ------------------------------------------------------------------------
    def p_judge(self, refresh=False):
        if refresh:
            self._judge = None
        return self.judged()

    def p_convergence(self):
        if self._conv is None:
            self._conv = judge.run_convergence(self.src)
        return self._conv

    def p_graph(self):
        return {"source": self.src.describe(), **self.graph.stats()}

    def p_node(self, id):
        nid = self.graph.resolve(id)
        if not nid:
            raise KeyError(f"nó não encontrado: {id}")
        n = self.graph.node(nid)
        n["transitive_dependencies"] = self.graph.closure(nid, "down")
        n["transitive_dependents"] = self.graph.closure(nid, "up")
        if n["type"] == "linha":
            n["judge"] = next(l for l in self.judged()["lines"] if l["id"] == n["line"])
        return n

    def _piece(self, pid_):
        n = self.graph.nodes[pid_]
        st = n.get("registered_status")
        proof = n.get("proof_theorem")
        aud = self.graph.audit.get(proof) if proof else None
        return {"id": pid_, "kind": n.get("kind_label"), "registered_status": st,
                "state": n["state"], "category": f"{n['state']}: {states.MEANING[n['state']]} ({n['state_reason']})",
                "lean": n.get("lean"), "proof_theorem": proof,
                "saved_audit": aud, "pending": n["state"] != "VERIFIED"}

    def p_route(self, target="FINAL_ROOT"):
        nid = self.graph.resolve(target)
        if not nid:
            raise KeyError(f"alvo não encontrado: {target}")
        n = self.graph.nodes[nid]
        jl = {l["id"]: l for l in self.judged()["lines"]}
        if n["type"] == "raiz":
            lines = []
            for ln in self.graph.lines():
                j = jl[ln["line"]]
                pieces = [self._piece(p) for p in sorted(self.graph.down["linha:" + ln["line"]]) if not p.startswith("decl:")]
                lines.append({"line": ln["line"], "problem": ln["problem"], "state": j["final_state"],
                              "judge_label": j["judge_label"],
                              "pending": [x["id"] for x in pieces if x["pending"]]})
            cm = self.graph.nodes["CLOSED_MATH"]
            return {"target": "FINAL_ROOT", "rule": "FINAL_ROOT S é um tipo; fechar é demonstrar Nonempty (FINAL_ROOT S) "
                    "(ATK.FinalRootSpec.final_root_nonempty_iff). O juiz (universal_green.py) só certifica com as 7 linhas "
                    "fechadas e o portão CLOSED_MATH compilado sem hipóteses.",
                    "final_root": self.judged()["summary"]["FINAL_ROOT"],
                    "closed_math_gate": {"file": cm["gate_file"], "present": cm["gate_present"],
                                         "state": self.judged()["closed_math_gate_state"]},
                    "summary": self.judged()["summary"], "lines": lines}
        if n["type"] == "linha":
            j = jl[n["line"]]
            pieces = [self._piece(p) for p in sorted(self.graph.down[nid]) if not p.startswith("decl:")]
            tpl = n.get("template")
            tpl_text = None
            if tpl and os.path.isfile(os.path.join(self.src.kernel, tpl)):
                tpl_text = read_text(os.path.join(self.src.kernel, tpl))[:6000]
            return {"target": n["line"], "problem": n["problem"], "statement": n["statement"],
                    "judge_state": j["final_state"], "state_reason": j["final_state_reason"],
                    "judge_label": j["judge_label"], "gate": j["gate"],
                    "external_proof": j["external_proof"], "saved_kernel_evidence": j["saved_kernel_evidence"],
                    "producer": n["producer"], "producer_equivalence": n["producer_equivalence"],
                    "producer_note": n.get("producer_note"),
                    "warning": ("O produtor é equivalente ao enunciado pela declaração acima: fechar o produtor é "
                                "fechar o problema, não um atalho.") if n.get("producer_equivalence") else None,
                    "pieces": pieces, "pending": [x["id"] for x in pieces if x["pending"]],
                    "gate_template": {"path": tpl, "text": tpl_text},
                    "refutation": {"gate_file": n.get("refutation_gate_file"), "statement": n.get("refutation_statement")}}
        if n["type"] == "obrigacao":
            piece = self._piece(nid)
            decls = [self.graph.nodes[d] for d in sorted(self.graph.down[nid])]
            return {"target": nid, **piece, "problem": n.get("problem"), "ref": n.get("ref"),
                    "progress": n.get("progress"), "declarations": decls,
                    "lines": sorted(self.graph.up[nid])}
        return {"target": nid, "node": self.graph.node(nid)}

    def p_census(self):
        base = os.path.join(self.src.kernel, "ATK")
        files = sorry = axioms = 0
        with_sorry = []
        for d, _, fs in os.walk(base):
            for f in fs:
                if not f.endswith(".lean"):
                    continue
                files += 1
                code = read_text(os.path.join(d, f))
                code = re.sub(r"/-.*?-/", "", code, flags=re.S)
                code = re.sub(r"--.*", "", code)
                k = len(re.findall(r"\bsorry\b", code))
                a = len(re.findall(r"^\s*axiom\s", code, re.M))
                sorry, axioms = sorry + k, axioms + a
                if k or a:
                    with_sorry.append({"file": os.path.relpath(os.path.join(d, f), self.src.kernel),
                                       "sorry": k, "axiom": a})
        return {"scope": "leitura sintática de atk-kernel/ATK; não substitui a compilação",
                "lean_files": files, "declarations": len(self.graph.decls), "sorry": sorry, "axiom_decls": axioms,
                "files_with_sorry_or_axiom": sorted(with_sorry, key=lambda x: -x["sorry"] - x["axiom"])[:60]}

    def p_kernel(self):
        return judge.kernel_environment(self.src)

    def p_journal(self, n=30):
        return {"verify": self.journal.verify(), "tail": self.journal.tail(int(n))}


    # ---- validação, agente, cotas, lógica -------------------------------------------------
    def p_validate(self):
        if not self.registry:
            return {"ok": False, "motivo": "registro único ausente (registro/GLOBAL_STATE.json na cópia ou em MCORE_REGISTRO_REF)"}
        return registry.validate(self.src, self.registry, self.judged())

    def p_agent(self, repos=None):
        import subprocess
        import sys
        repos = repos or [os.path.join(self.src.root, ".git")]
        if not isinstance(repos, list) or not all(isinstance(r, str) for r in repos):
            raise ValueError("repos deve ser uma lista de caminhos")
        for r in repos:
            if not os.path.isdir(r):
                raise FileNotFoundError(f"repositório git não encontrado: {r}")
        script = os.path.join(self.src.kernel, "mcnf", "composicao.py")
        p = subprocess.run([sys.executable, "-I", "-B", script, *repos], capture_output=True, text=True,
                           timeout=1800, cwd=self.src.kernel)
        if p.returncode != 0:
            raise RuntimeError(p.stderr[-2000:])
        full = json.loads(p.stdout)
        out_dir = os.path.join(os.path.dirname(self.journal.path), "agente")
        os.makedirs(out_dir, exist_ok=True)
        sha = hashlib.sha256(p.stdout.encode()).hexdigest()
        with open(os.path.join(out_dir, f"composicao-{sha[:16]}.json"), "w", encoding="utf-8") as f:
            f.write(p.stdout)
        lines = {}
        for k, v in (full.get("por_linha") or {}).items():
            lines[k] = {"fecha_sem_prova_externa": v.get("fecha_sem_prova_externa"),
                        "fecha_com_prova_externa": v.get("fecha_com_prova_externa"),
                        "rotas_restantes": v.get("rotas_restantes"),
                        "melhores_rotas": [{"teorema": r.get("teorema"), "arquivo": r.get("arquivo"),
                                            "abertas": [a.get("premissa") for a in r.get("abertas", [])]}
                                           for r in (v.get("melhores_rotas") or [])[:3]]}
        return {"agente": "Shanti Draconis — composição (atk-kernel/mcnf/composicao.py)",
                "script": self.src.provenance("atk-kernel/mcnf/composicao.py"), "repos": repos,
                "arquivos": full.get("arquivos"), "teoremas_sem_hipoteses": full.get("teoremas_sem_hipoteses"),
                "implicacoes": full.get("implicacoes"), "inconsistencia": full.get("inconsistencia"),
                "linhas": lines, "saida_sha256": sha, "saida_arquivo": f"agente/composicao-{sha[:16]}.json",
                "natureza": "leitura textual das rotas; candidatos para o kernel, não certificado",
                "certificado_emitido": full.get("certificado_emitido", False)}

    PROVEN_EDGE = ("verificado", "VERIFIED", "provada", "kernel")

    def p_axes(self):
        """Cada problema tem o seu eixo; todos coexistem. Estado global = produto dos 7 vetores; operações
        componente a componente; acoplamento entre eixos só pelas arestas cruzadas provadas."""
        a = self.algebra
        j = self.judged()
        axes = {}
        for l in j["lines"]:
            v = l.get("vetor")
            if v:
                pro, contra = a.from_vfcn(v["verdadeiro"], v["falso"], v["coexistente"], v["nada"])
            else:
                pro, contra, _ = self._prop_lookup(l["id"])
            reg_line = (((self.registry or {}).get("data") or {}).get("linhas") or {}).get(l["id"]) or {}
            axes[l["id"]] = {"problema": l["problem"], "estado": l["final_state"], **a.vec(pro, contra),
                             "quantitativo": reg_line.get("quantitativo"), "residual": reg_line.get("residual")}
        g = registry.load_cross_graph(self.src)
        coupling, proven = {}, []
        if g:
            m = g["data"].get("matriz_7x7") or {}
            for i, row in m.items():
                for k, cell in row.items():
                    if i == k or i not in axes or k not in axes or not cell.get("arestas"):
                        continue
                    ok = any(w in str(cell.get("estado", "")) for w in self.PROVEN_EDGE) and \
                        "nao_verificado" not in str(cell.get("estado", ""))
                    coupling[f"{i}→{k}"] = {"arestas": cell["arestas"], "estado": cell.get("estado"), "provada": ok,
                                            "exemplos": [e.get("teorema") for e in (cell.get("exemplos") or [])][:3]}
                    if ok:
                        proven.append(f"{i}→{k}")
        meet = a.conj([tuple(x["pro_contra"]) for x in axes.values()])
        return {"estrutura": "produto de 7 bireticulados V/F/C/N, um por problema; operações componente a componente",
                "eixos": axes, "acoplamento": coupling, "acoplamento_provado": proven,
                "eixos_independentes": not proven,
                "fonte_acoplamento": g["origin"] if g else "matriz 7×7 ausente (atk-kernel/mcnf/grafo.py)",
                "encontro_dos_eixos": {**a.vec(*meet), "leitura": "∧ dos 7 eixos: é o que a condição `statement` de "
                                       "VERIFIED_INDEX exige (todos em V = 1)"},
                "regras": "eixo a eixo: ∧ = (mín pró, máx contra), ¬ troca pró e contra (convergencia.py); "
                          "sem aresta cruzada provada, nenhum eixo altera outro"}

    def axes_op(self, op, other=None):
        """Operação componente a componente no produto: ¬ de cada eixo, ou ∧/∨ com outro estado global."""
        a = self.algebra
        mine = {k: tuple(v["pro_contra"]) for k, v in self.p_axes()["eixos"].items()}
        if op == "nao":
            return {k: a.vec(*a.neg(v)) for k, v in mine.items()}
        theirs = {k: tuple(v) for k, v in (other or {}).items()}
        f = a.conj if op == "e" else a.disj
        return {k: a.vec(*f([mine[k], theirs.get(k, mine[k])])) for k in mine}

    def p_cota(self, cota="O1m", **params):
        return cotas.run(self.src, cota, **params)

    @property
    def algebra(self):
        if self._alg is None:
            self._alg = Algebra(self.src, self.graph.audit)
        return self._alg

    def _prop_lookup(self, name):
        a = self.algebra
        if name.upper() in ("I", "0/0"):
            return 50, 50, "I = (½,½) (lote 003)"
        nid = self.graph.resolve(name)
        if not nid:
            raise KeyError(f"proposição desconhecida: {name}")
        n = self.graph.nodes[nid]
        if n["type"] == "linha":
            l = next(x for x in self.judged()["lines"] if x["id"] == n["line"])
            v = l.get("vetor")
            st = l["final_state"]
        elif n["type"] == "raiz":
            fr = self.judged()["summary"]["FINAL_ROOT"]
            v, st = fr.get("vetor"), fr["state"]
        else:
            v, st = n.get("vetor"), n.get("state")
        if not v:
            v = {"VERIFIED": (100, 0, 0, 0), "CLOSED_MATH": (100, 0, 0, 0), "REFUTED": (0, 100, 0, 0),
                 "PROOF_REQUIRED": (50, 0, 0, 50), "VERIFICATION_REQUIRED": (50, 0, 0, 50)}.get(st, (0, 0, 0, 100))
            v = dict(zip(("verdadeiro", "falso", "coexistente", "nada"), v))
        pro, contra = a.from_vfcn(v["verdadeiro"], v["falso"], v["coexistente"], v["nada"])
        return pro, contra, f"{nid}: {st}"

    def p_logic(self, expr):
        expr = str(expr).strip()
        if re.search(r"[*/]", expr) and not re.search(r"[∧∨¬&|]", expr):
            return {"tipo": "estados de comportamento", **self.algebra.evaluate(expr)}
        return {"tipo": "proposição V/F/C/N", **self.algebra.evaluate_prop(expr, self._prop_lookup)}

    # ---- propostas ------------------------------------------------------------------------
    def propose(self, text, author="usuario"):
        ids = [self.graph.resolve(x) for x in re.findall(r"\b(?:[BOL]\d+m?|FINAL_ROOT)\b", text) if self.graph.resolve(x)]
        for name in ("riemann", "beal", "navier", "p vs np", "hodge", "bsd", "yang"):
            if name in text.lower():
                ids.append(self.graph.resolve(name))
        rec = {"text": text, "author": author, "targets": sorted({i for i in ids if i}), "state": "HIPOTESE",
               "rule": "Proposta registrada. Não muda nenhum status: só conta quando virar teorema Lean sem hipóteses "
                       "e o portão do M-Core aceitar.", "mcore_commit": self.src.commit}
        e = self.journal.append("proposta", rec)
        return {**rec, "seq": e["seq"], "hash": e["hash"]}
