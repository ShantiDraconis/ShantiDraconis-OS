"""Raciocínio na álgebra do indeterminado, a partir das definições já formalizadas no M-Core.

Duas camadas, ambas lidas do M-Core (nada redefinido à mão):

1. Estados de comportamento (ATK.IndeterminacyStates, atk-kernel/ATK/IndeterminacyStates.lean):
   Estado7 = zero | finito | maisInf | menosInf | oscila | indeterminado | foraDominio; as tabelas `mulTab` e
   `divTab` são lidas do arquivo Lean e aplicadas com a mesma regra de casamento do Lean (primeira linha que
   casa, `_` casa tudo). Correção provada no kernel: `mulTab_correta`, `divTab_correta`; `0/0` não tem estado
   determinado correto: `zero_div_zero_cinco_faces`, `zero_div_zero_sem_estado_correto`.
2. Vetores V/F/C/N (Veritas, atk-kernel/mcnf/convergencia.py): (pró, contra) com ∧ = (mín pró, máx contra),
   ¬ troca pró e contra, e o relatório V/F/C/N = (pró − c, contra − c, c = mín, nada = 100 − máx).

O que este módulo faz: avalia expressões e proposições nessa semântica formal e diz qual definição ou teorema
justifica cada passo. O que não faz: não decide matemática aberta, não emite certificado, não confere vontade,
livre-arbítrio ou ética ao sistema; é uma semântica formal aplicada mecanicamente.
"""
import importlib.util
import os
import re

from .io import read_text

LEAN_REL = "atk-kernel/ATK/IndeterminacyStates.lean"
ESTADOS7 = ["zero", "finito", "maisInf", "menosInf", "oscila", "indeterminado", "foraDominio"]
ALIASES = {"0": "zero", "zero": "zero", "finito": "finito", "c": "finito", "inf": "maisInf", "+inf": "maisInf",
           "∞": "maisInf", "+∞": "maisInf", "maisinf": "maisInf", "-inf": "menosInf", "-∞": "menosInf",
           "menosinf": "menosInf", "oscila": "oscila", "i": "indeterminado", "indeterminado": "indeterminado",
           "fora": "foraDominio", "foradominio": "foraDominio"}
THEOREMS = {"*": "ATK.IndeterminacyStates.mulTab_correta", "/": "ATK.IndeterminacyStates.divTab_correta"}
REFINA_LINES = ("| indeterminado, _ => true", "| s, r => decide (s = r)")


def _parse_table(src, name):
    m = re.search(r"^def " + name + r" : Estado7 → Estado7 → Estado7\n((?:\s+\|.*\n)+)", src, re.M)
    if not m:
        raise ValueError(f"definição {name} não encontrada em {LEAN_REL}")
    rows = []
    for line_no_offset, line in enumerate(m.group(1).splitlines()):
        mm = re.match(r"\s*\|\s*(\w+)\s*,\s*(\w+)\s*=>\s*(\w+)\s*$", line)
        if not mm:
            raise ValueError(f"linha não reconhecida em {name}: {line!r}")
        a, b, c = mm.groups()
        for x in (a, b, c):
            if x != "_" and x not in ESTADOS7:
                raise ValueError(f"estado desconhecido {x} em {name}")
        rows.append((a, b, c, line.strip()))
    start = src[:m.start()].count("\n") + 2
    return rows, start


class Algebra:
    def __init__(self, source, audit=None):
        self.src = source
        path = os.path.join(source.root, LEAN_REL)
        self.available = os.path.isfile(path)
        self.audit = audit or {}
        if not self.available:
            return
        text = read_text(path)
        self.provenance = source.provenance(LEAN_REL)
        self.tables = {"*": _parse_table(text, "mulTab"), "/": _parse_table(text, "divTab")}
        self.refina_ok = all(l in text for l in REFINA_LINES)
        conv = os.path.join(source.kernel, "mcnf", "convergencia.py")
        self.veritas = None
        if os.path.isfile(conv):
            spec = importlib.util.spec_from_file_location("mcore_convergencia_logica", conv)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            self.veritas = mod
            self.veritas_provenance = source.provenance("atk-kernel/mcnf/convergencia.py")

    # ---- estados de comportamento ---------------------------------------------------------
    def apply(self, op, a, b):
        rows, start = self.tables[op]
        for i, (x, y, z, text) in enumerate(rows):
            if (x == "_" or x == a) and (y == "_" or y == b):
                return z, {"tabela": "mulTab" if op == "*" else "divTab", "linha_lean": text,
                           "arquivo": LEAN_REL, "linha": start + i}
        raise ValueError("tabela sem caso para a entrada")

    def refina(self, s, r):
        return s == "indeterminado" or s == r

    def _tok(self, t):
        k = ALIASES.get(t.lower())
        if k:
            return k
        try:
            return "zero" if float(t) == 0 else "finito"
        except ValueError:
            raise ValueError(f"termo desconhecido: {t} (use 0, finito, inf, -inf, oscila, I, fora ou um número)")

    def evaluate(self, expr):
        """Avalia uma expressão com * e / (esquerda para a direita, parênteses permitidos)."""
        if not self.available:
            raise RuntimeError(f"{LEAN_REL} ausente nesta revisão do M-Core")
        tokens = re.findall(r"\(|\)|\*|/|[^\s()*/]+", expr)
        if not tokens:
            raise ValueError("expressão vazia")
        steps, pos = [], 0

        def term():
            nonlocal pos
            if pos >= len(tokens):
                raise ValueError("expressão incompleta")
            t = tokens[pos]
            pos += 1
            if t == "(":
                v = chain()
                if pos >= len(tokens) or tokens[pos] != ")":
                    raise ValueError("falta ')'")
                pos += 1
                return v
            return self._tok(t)

        def chain():
            nonlocal pos
            v = term()
            while pos < len(tokens) and tokens[pos] in ("*", "/"):
                op = tokens[pos]
                pos += 1
                w = term()
                r, why = self.apply(op, v, w)
                ax = self.audit.get(THEOREMS[op])
                steps.append({"passo": f"{v} {op} {w} = {r}", **why, "correcao": THEOREMS[op],
                              "correcao_auditada": ax})
                v = r
            return v

        val = chain()
        if pos != len(tokens):
            raise ValueError(f"sobrou '{' '.join(tokens[pos:])}'")
        notes = []
        if any(s["passo"].startswith("zero / zero") for s in steps):
            notes.append("0/0: as cinco faces ocorrem (ATK.IndeterminacyStates.zero_div_zero_cinco_faces), então "
                         "nenhum estado determinado é correto e `indeterminado` é forçado "
                         "(zero_div_zero_sem_estado_correto).")
        if val == "indeterminado":
            notes.append("`indeterminado` é o mínimo da ordem de informação (indeterminado_minimo): não afirma "
                         "nada sobre o limite; refinar exige informação além da tabela.")
        return {"expressao": expr, "estado": val, "passos": steps, "notas": notes,
                "fonte": self.provenance, "ordem_de_informacao_conferida": self.refina_ok}

    # ---- vetores V/F/C/N -------------------------------------------------------------------
    # Toda afirmação vale um vetor (V, F, C, N) com soma 1: V e F ao mesmo tempo, a parte comum é C
    # (coexistente) e o que nenhuma evidência cobre é N. Internamente é o par (pró, contra) em 0..100 do
    # convergencia.py: V = pró − c, F = contra − c, C = c = mín(pró, contra), N = 100 − máx(pró, contra).
    def vec(self, pro, contra):
        if not self.veritas:
            raise RuntimeError("convergencia.py ausente nesta revisão do M-Core")
        r = self.veritas.rel(pro, contra)
        frac = {k[0].upper(): round(v / 100, 4) for k, v in r.items()}
        return {"pro_contra": [pro, contra], "VFCN": [frac["V"], frac["F"], frac["C"], frac["N"]],
                "VFCN_pct": list(r.values()), "booleano": self.veritas.final((pro, contra))}

    @staticmethod
    def from_vfcn(v, f, c, n):
        """Vetor do registro (porcentagens V/F/C/N) → (pró, contra)."""
        return (v + c, f + c)

    def conj(self, vectors):
        p, c = self.veritas.conj([tuple(v) for v in vectors])
        return (p, c)

    def disj(self, vectors):
        # dual por De Morgan sobre a conjunção do convergencia.py: a ∨ b = ¬(¬a ∧ ¬b)
        p, c = self.veritas.conj([(v[1], v[0]) for v in vectors])
        return (c, p)

    @staticmethod
    def neg(v):
        return (v[1], v[0])

    def evaluate_prop(self, expr, lookup):
        """Avalia proposições com ¬, ∧, ∨ e parênteses. `lookup(nome)` devolve (pró, contra, origem)."""
        txt = (expr.replace("∧", " & ").replace("∨", " | ").replace("¬", " ~ "))
        txt = re.sub(r"\b(e|and)\b", " & ", txt)
        txt = re.sub(r"\b(ou|or)\b", " | ", txt)
        txt = re.sub(r"\b(nao|não|not)\b", " ~ ", txt)
        tokens = re.findall(r"\(|\)|&|\||~|[^\s()&|~]+", txt)
        pos, leaves = 0, []

        def atom():
            nonlocal pos
            if pos >= len(tokens):
                raise ValueError("proposição incompleta")
            t = tokens[pos]
            pos += 1
            if t == "~":
                return self.neg(atom())
            if t == "(":
                v = disj()
                if pos >= len(tokens) or tokens[pos] != ")":
                    raise ValueError("falta ')'")
                pos += 1
                return v
            pro, contra, origin = lookup(t)
            leaves.append({"nome": t, **self.vec(pro, contra), "origem": origin})
            return (pro, contra)

        def conj():
            nonlocal pos
            vs = [atom()]
            while pos < len(tokens) and tokens[pos] == "&":
                pos += 1
                vs.append(atom())
            return self.conj(vs) if len(vs) > 1 else vs[0]

        def disj():
            nonlocal pos
            vs = [conj()]
            while pos < len(tokens) and tokens[pos] == "|":
                pos += 1
                vs.append(conj())
            return self.disj(vs) if len(vs) > 1 else vs[0]

        v = disj()
        if pos != len(tokens):
            raise ValueError(f"sobrou '{' '.join(tokens[pos:])}'")
        return {"proposicao": expr, "valor": self.vec(*v), "folhas": leaves,
                "regras": RULES, "fonte": getattr(self, "veritas_provenance", None)}


RULES = {
    "valor": "(V, F, C, N) com soma 1; C = mín(pró, contra), N = 1 − máx(pró, contra) (convergencia.py, rel)",
    "∧": "(mín pró, máx contra) — convergencia.py, conj",
    "¬": "troca pró e contra — convergencia.py: OPEN_MATH = ¬CLOSED_MATH",
    "∨": "¬(¬a ∧ ¬b): dual por De Morgan, derivado das duas regras acima",
    "booleano": "só existe quando o vetor é puro: (1,0,0,0) = verdadeiro, (0,1,0,0) = falso (convergencia.py, final)",
    "I": "(pró, contra) = (50, 50): V = F = 0, C = N = ½ — leitura do gato (½,½) no lote 003 (retorno de worker "
         "ainda não verificado no M-Core)",
    "estado → vetor": "o do registro único (registro/GLOBAL_STATE.json, campo vetor): VERIFIED e CLOSED_MATH = V, "
                      "REFUTED = F, PROOF_REQUIRED e VERIFICATION_REQUIRED = ½V + ½N, demais = N",
}
