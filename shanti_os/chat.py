"""Interface de conversa.

Dois motores:
  * determinístico (padrão, sem custo): entende pedidos em português e chama os programas do sistema;
  * Claude (opcional): liga com SHANTI_LLM=claude e uma credencial da API da Anthropic. Ele só enxerga o M-Core
    pelos mesmos programas (somente leitura) e só pode registrar propostas como HIPÓTESE.

Em qualquer motor, o estado de uma linha vem do juiz do M-Core. Nenhuma resposta marca nada como provado.
"""
import json
import os
import re
import unicodedata

from . import states

HELP = """Posso consultar e rodar a lógica de fechamento do M-Core. Exemplos:

- `estado` — FINAL_ROOT e as 7 linhas, como o juiz (universal_green.py) as vê agora
- `estados` — os oito estados de obrigação e o que cada um significa
- `rota BSD` ou `o que falta para Riemann` — peças pendentes da linha, portão e esqueleto do teorema terminal
- `O6`, `B1`, `L4` — uma obrigação com status registrado, declarações Lean, arquivo, linha e commit
- `convergência` — vetores V/F/C/N de CLOSED_MATH e OPEN_MATH
- `censo` — arquivos Lean, declarações, sorry e axiom em atk-kernel/ATK
- `kernel` — se o Lean e a saída de compilação estão disponíveis neste ambiente
- `avaliar 0/0`, `avaliar 0*inf` — estado na álgebra do indeterminado (tabelas do Lean do M-Core)
- `avaliar O1m ∧ B1`, `avaliar ¬RH`, `avaliar I` — valor (V, F, C, N) da proposição, com soma 1
- `cota O1m 200 45` (N, dígitos) ou `cota B2 300` — cálculo numérico reproduzível; evidência, não prova
- `eixos` — os 7 eixos (V, F, C, N), um por problema, e o acoplamento provado entre eles
- `validar` — confere o registro único do M-Core sem recompilar
- `agente` — roda a composição de rotas do agente Shanti Draconis
- `proponho: ...` — registra uma ideia como HIPÓTESE no diário, ligada às obrigações citadas
- `diário` — verifica a cadeia de hash e mostra as últimas entradas

Uma linha só aparece como fechada quando o portão do M-Core aceita um teorema sem hipóteses."""


def _norm(t):
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _fmt_status(judged):
    s = judged["summary"]
    env = judged["kernel_environment"]
    fr = s["FINAL_ROOT"]
    head = (f"**FINAL_ROOT: CLOSED_MATH** (certificado `{fr['certificate_sha256'][:16]}`)" if fr["state"] == "CLOSED_MATH"
            else f"**FINAL_ROOT: {fr['state']}** — {fr['text']}")
    out = [head,
           f"UNIVERSAL_GREEN = {str(s['UNIVERSAL_GREEN']).lower()} · linhas fechadas pelo juiz: {s['LINES_GREEN']} · "
           f"portão CLOSED_MATH: {judged['closed_math_gate_state']}",
           f"Pontes no kernel (registro): {s['BRIDGES_IN_KERNEL']} · produtores abertos: {s['PRODUCERS_OPEN']} · "
           f"ligações abertas: {s['LINKINGS_OPEN']}", "",
           "| Linha | Estado | V/F/C/N | Motivo |", "|---|---|---|---|"]
    for l in judged["lines"]:
        v = l.get("vetor")
        vv = "/".join(str(v[k]) for k in ("verdadeiro", "falso", "coexistente", "nada")) if v else "—"
        out.append(f"| {l['problem']} | {l['final_state']} | {vv} | {l['final_state_reason']} |")
    src = judged["source"]
    out += ["", f"M-Core `{(src['commit'] or '?')[:12]}` ({src['branch']}). Kernel Lean aqui: "
            + ("disponível" if env["lake"] else "indisponível") + "; saída de compilação: "
            + ("presente" if env["file_status"] else "ausente") + "."]
    return "\n".join(out)


def _fmt_route(r):
    if r["target"] == "FINAL_ROOT":
        fr = r["final_root"]
        out = [f"**FINAL_ROOT: {fr['state']}** — " + (fr.get("text") or "certificado pelo juiz"), "", r["rule"], "",
               "| Linha | Estado | Pendentes |", "|---|---|---|"]
        out += [f"| {l['problem']} | {l['state']} | {', '.join(l['pending']) or '—'} |" for l in r["lines"]]
        out.append(f"\nPortão CLOSED_MATH (`{r['closed_math_gate']['file']}`): {r['closed_math_gate']['state']} ("
                   + ("presente" if r["closed_math_gate"]["present"] else "ausente") + ").")
        return "\n".join(out)
    if "statement" in r:
        out = [f"**{r['problem']}** — enunciado `{r['statement']}`",
               f"Estado: {r['judge_state']} — {r['state_reason']}",
               f"Juiz (universal_green.py): {r['judge_label']}",
               f"Produtor: `{r['producer']}`"]
        if r.get("warning"):
            out.append(f"Atenção: {r['warning']} (`{r['producer_equivalence']}`)")
        out += ["", "| Peça | Tipo | Estado | Status registrado |", "|---|---|---|---|"]
        out += [f"| {p['id']} | {p['kind']} | {p['category']} | {p['registered_status']} |" for p in r["pieces"]]
        tpl = r["gate_template"]
        if tpl.get("path"):
            out.append(f"\nPortão terminal: `{r['gate']['file']}`, teorema `{r['gate']['theorem']}`; molde em `{tpl['path']}`.")
        if r["refutation"].get("gate_file"):
            out.append(f"Rota de refutação: `{r['refutation']['statement']}` em `{r['refutation']['gate_file']}`.")
        return "\n".join(out)
    if "registered_status" in r:
        out = [f"**{r['target']}** ({r['kind']}, {r.get('problem')}) — {r['category']}; status registrado `{r['registered_status']}`",
               f"Lean: `{r.get('lean')}`"]
        if r.get("ref"):
            out.append(f"Referência: {r['ref']}")
        for d in r["declarations"]:
            pv = d.get("provenance")
            where = f"{pv['path']}:{pv['line']} (blob {pv['blob'][:10]}, commit {(pv['commit'] or '?')[:10]})" if pv else d.get("note")
            aud = d.get("saved_audit")
            audtxt = (f"; auditoria salva: axiomas {aud['axioms']}" + (" (só padrão)" if aud["standard_only"] else " (fora do padrão)")) if aud else ""
            out.append(f"- `{d['name']}` — {where}{audtxt}")
        if r.get("progress"):
            out.append(f"\nProgresso registrado: {r['progress'][:1200]}")
        out.append("\nUsada por: " + ", ".join(x.replace("linha:", "") for x in r["lines"]))
        return "\n".join(out)
    return "```json\n" + json.dumps(r, ensure_ascii=False, indent=1)[:4000] + "\n```"


def _vfcn(v):
    return "(" + ", ".join(f"{x:g}" for x in v["VFCN"]) + ")"


def _fmt_logic(r):
    if r["tipo"] == "estados de comportamento":
        out = [f"`{r['expressao']}` → **{r['estado']}**"]
        for p in r["passos"]:
            ax = p.get("correcao_auditada")
            out.append(f"- {p['passo']} — `{p['linha_lean']}` ({p['arquivo']}:{p['linha']}); correção "
                       f"`{p['correcao']}`" + (f", auditoria salva {ax['axioms']}" if ax else ""))
        out += [f"\n{n}" for n in r["notas"]]
        return "\n".join(out)
    v = r["valor"]
    out = [f"`{r['proposicao']}` → (V, F, C, N) = **{_vfcn(v)}**"
           + (f", booleano {str(v['booleano']).lower()}" if v["booleano"] is not None else ", sem booleano (vetor não puro)")]
    out += [f"- {f['nome']}: {_vfcn(f)} — {f['origem']}" for f in r["folhas"]]
    out.append("\nRegras: ∧ = (mín pró, máx contra), ¬ troca pró e contra (convergencia.py); ∨ é o dual por De Morgan.")
    return "\n".join(out)


def _fmt_axes(r):
    out = ["Cada problema tem o seu eixo, e os 7 coexistem: o estado global é o produto dos vetores (V, F, C, N), "
           "com operações eixo a eixo.", "", "| Eixo | Estado | (V, F, C, N) | Quantitativo | Residual |", "|---|---|---|---|---|"]
    for k, v in r["eixos"].items():
        out.append(f"| {v['problema']} | {v['estado']} | {_vfcn(v)} | {v.get('quantitativo') if v.get('quantitativo') is not None else '—'}"
                   f"{'%' if v.get('quantitativo') is not None else ''} | {', '.join(v.get('residual') or []) or '—'} |")
    e = r["encontro_dos_eixos"]
    out.append(f"\nEncontro dos 7 eixos (∧): {_vfcn(e)}. {e['leitura']}.")
    if r["acoplamento"]:
        out.append("Arestas cruzadas no grafo de declarações: " + "; ".join(
            f"{k}: {c['arestas']} ({'provada' if c['provada'] else c['estado']})" for k, c in r["acoplamento"].items()
            if "fundamentos" not in k) + ".")
    out.append("Acoplamento provado: " + (", ".join(r["acoplamento_provado"]) or
                                          "nenhum; os eixos são independentes até uma aresta cruzada ser aceita pelo kernel") + ".")
    return "\n".join(out)


def _fmt_cota(r):
    res, err, ref = r["resultado"], r["erro"], r.get("comparacao_tabela_gravada")
    head = f"**Cota {r['cota']}** ({r['natureza']})\n{r['objeto']}\nParâmetros: {r['parametros']}"
    body = "\n".join(f"- {k}: {v}" for k, v in res.items())
    tail = f"\nErro: {err['estimativa_arredondamento']} ({err['como']})."
    if ref:
        tail += f"\nComparação com `{ref['file']['path']}` (blob {ref['file']['blob'][:10]}): " + \
                ", ".join(f"{k} {v}" for k, v in ref.items() if k != "file") + "."
    tail += f"\nSHA-256 da tabela: `{r['tabela_sha256']}`. M-Core `{(r['fonte']['mcore_commit'] or '?')[:10]}`."
    if r.get("leitura"):
        tail += "\n" + r["leitura"]
    return head + "\n" + body + tail


def _fmt_validate(v):
    if "schema" not in v:
        return v.get("motivo", "registro indisponível")
    out = [f"Registro único `{v['schema']}` ({v['origem']['ref']}, blob `{v['origem']['blob'][:10]}`, gerado em "
           f"{v['gerado_em']}): **{'válido' if v['ok'] else 'com problemas'}**.",
           f"- Valores nulos: {len(v['valores_nulos'])} · estados fora dos oito: {len(v['estados_invalidos'])}",
           f"- Entradas com blob diferente do registrado: {', '.join(v['entradas_desatualizadas']) or 'nenhuma'}",
           f"- Evidências de kernel conferidas: {v['evidencias_kernel']}; com fonte alterada desde a auditoria: "
           f"{len(v['evidencias_com_fonte_alterada'])}",
           f"- CLOSED_MATH sem aceitação do juiz: {', '.join(v['closed_math_sem_juiz']) or 'nenhum'}"]
    if v.get("evidencias_alteradas_na_copia_em_uso") is not None:
        out.append(f"- Contra a cópia do M-Core em uso (`{(v.get('copia_em_uso') or '?')[:10]}`), "
                   f"evidências com fonte diferente: {len(v['evidencias_alteradas_na_copia_em_uso'])}")
    if v.get("resumo"):
        out.append(f"- Estados no registro: {v['resumo'].get('por_estado')}")
    return "\n".join(out)


class DeterministicEngine:
    name = "deterministico"

    def __init__(self, system):
        self.os = system

    def answer(self, text, conversation=None):
        t = _norm(text).strip()
        o = self.os
        if not t or t in ("ajuda", "help", "?") or "o que voce faz" in t:
            return {"text": HELP}
        m = re.match(r"^(avaliar|avalie|calcule|calcular)\s+(.+)$", text.strip(), re.I)
        if m:
            r = o.run("logica", {"expr": m.group(2)})
            if r["process"]["status"] != "ok":
                return {"text": r["output"]["error"]}
            return {"text": _fmt_logic(r["output"]), "data": r}
        m = re.match(r"^cota\s+(\w+)\s*(\d+)?\s*(\d+)?", t)
        if m:
            cid = m.group(1).upper().replace("O1M", "O1m")
            params = {}
            if cid == "O1m":
                params = {"nmax": int(m.group(2) or 100), "prec": int(m.group(3) or 40)}
            elif cid == "B2":
                params = {"pmax": int(m.group(2) or 100)}
            r = o.run("cota", {"cota": cid, **params})
            if r["process"]["status"] != "ok":
                return {"text": r["output"]["error"]}
            return {"text": _fmt_cota(r["output"]), "data": r}
        if re.match(r"^eixos?\b", t):
            r = o.run("eixos")
            if r["process"]["status"] != "ok":
                return {"text": r["output"]["error"]}
            return {"text": _fmt_axes(r["output"]), "data": r}
        if re.match(r"^validar\b", t):
            r = o.run("validar")
            return {"text": _fmt_validate(r["output"]), "data": r}
        if re.match(r"^agente\b", t):
            r = o.run("agente")
            if r["process"]["status"] != "ok":
                return {"text": r["output"]["error"]}
            a = r["output"]
            rows = "\n".join(f"| {k} | {'sim' if v['fecha_sem_prova_externa'] else 'não'} | "
                             f"{'sim' if v['fecha_com_prova_externa'] else 'não'} | {v['rotas_restantes']} |"
                             for k, v in a["linhas"].items())
            return {"text": f"Agente (composição) sobre {len(a['repos'])} repositório(s): {a['arquivos']} arquivos, "
                            f"{a['teoremas_sem_hipoteses']} teoremas sem hipóteses, {a['implicacoes']} implicações. "
                            f"False estabelecido: {a['inconsistencia'].get('False_estabelecido')}.\n\n"
                            "| Linha | Fecha sem prova externa | Fecha com prova externa | Rotas restantes |\n|---|---|---|---|\n"
                            + rows + f"\n\nSaída `{a['saida_sha256'][:16]}`. {a['natureza']}.", "data": r}
        if re.match(r"^(proponho|proposta|hipotese|conjectura|ideia)\b", t):
            body = re.sub(r"^\s*\S+\s*:?\s*", "", text, count=1).strip() or text
            p = o.propose(body)
            alvo = ", ".join(x.replace("linha:", "") for x in p["targets"]) or "nenhuma obrigação citada"
            return {"text": f"Registrei como **HIPÓTESE** (entrada {p['seq']} do diário, hash `{p['hash'][:12]}`). "
                            f"Ligada a: {alvo}.\n\n{p['rule']}", "data": p}
        ids = re.findall(r"\b([bol]\d+m?)\b", t)
        target = None
        for w in ("riemann", "beal", "navier", "p vs np", "pnp", "hodge", "bsd", "yang", "rh", "ns", "ym",
                  "final_root", "final root", "raiz"):
            if re.search(r"\b" + re.escape(w) + r"\b", t):
                target = "FINAL_ROOT" if w in ("final_root", "final root", "raiz") else w
                break
        if re.search(r"\b(rota|caminho|falta|pendente|fechar|fecha|plano)\b", t) or (target and not ids and target != "FINAL_ROOT"):
            r = o.run("rota", {"target": target or (ids[0].upper() if ids else "FINAL_ROOT")})
            if r["process"]["status"] != "ok":
                return {"text": r["output"]["error"]}
            return {"text": _fmt_route(r["output"]), "data": r}
        if ids:
            r = o.run("rota", {"target": ids[0].upper()})
            if r["process"]["status"] != "ok":
                return {"text": r["output"]["error"]}
            return {"text": _fmt_route(r["output"]), "data": r}
        if re.search(r"\bestados\b", t):
            return {"text": "\n".join(f"- `{k}` — {v}" for k, v in states.MEANING.items())
                    + "\n\nToda obrigação tem um destes estados; nenhuma fica vazia. CLOSED_MATH e REFUTED só vêm do juiz do M-Core."}
        if re.search(r"\b(converg|vetor|vfcn|v/f/c/n|open_math|closed_math)", t):
            r = o.run("convergencia")
            c = r["output"]
            if not c.get("available"):
                return {"text": "Convergência indisponível: " + c.get("reason", "")}
            s = c["summary"]
            lines = ", ".join(f"{k} {v}%" for k, v in s["linhas"].items())
            return {"text": f"CLOSED_MATH V/F/C/N = {s['CLOSED_MATH']['V/F/C/N']} (quantitativo {s['CLOSED_MATH']['quantitativo']}%, "
                            f"booleano {s['CLOSED_MATH']['booleano']}).\nOPEN_MATH V/F/C/N = {s['OPEN_MATH']['V/F/C/N']}.\n"
                            f"Por linha: {lines}.\nResidual: {', '.join(s['residual'])}.\n\n{c['note']}", "data": r}
        if re.search(r"\b(censo|sorry|axiom)\b", t):
            r = o.run("censo")
            c = r["output"]
            return {"text": f"{c['lean_files']} arquivos Lean, {c['declarations']} declarações, {c['sorry']} `sorry` e "
                            f"{c['axiom_decls']} `axiom` fora de comentários ({c['scope']}).", "data": r}
        if re.search(r"\b(kernel|lean|lake|compil)", t):
            r = o.run("kernel")
            e = r["output"]
            return {"text": f"lake: {e['lake'] or 'não instalado'} · lean: {e['lean'] or 'não instalado'} · "
                            f"saída de compilação (reports/file_status.txt): {'presente' if e['file_status'] else 'ausente'}. "
                            "Sem essas duas coisas o juiz não aceita nenhum portão neste ambiente.", "data": r}
        if re.search(r"\b(diario|historico|registro|cadeia)\b", t):
            r = o.run("diario", {"n": 10}, record=False)
            v = r["output"]["verify"]
            items = "\n".join(f"- #{e['seq']} {e['kind']} {e['at']} `{e['hash'][:10]}`" for e in r["output"]["tail"])
            return {"text": f"Cadeia {'íntegra' if v['ok'] else 'QUEBRADA na entrada ' + str(v.get('broken_at'))}"
                            f" ({v.get('length', 0)} entradas).\n{items}", "data": r}
        if re.search(r"\b(grafo|dependencia|dependencias|mapa)\b", t):
            r = o.run("grafo")
            g = r["output"]
            return {"text": f"Grafo: {g['nodes']} nós, {g['edges']} arestas ({g['by_type']}); "
                            f"{g['lean_declarations_indexed']} declarações Lean indexadas; "
                            f"{len(g['declarations_not_found'])} referências sem declaração encontrada.", "data": r}
        if re.search(r"\b(estado|status|painel|resumo|como esta|green|verde)\b", t) or target == "FINAL_ROOT":
            r = o.run("juiz")
            return {"text": _fmt_status(r["output"]), "data": r}
        return {"text": "Não reconheci o pedido. " + HELP}


SYSTEM_PROMPT = """Você é o Shanti Draconis dentro do Shanti OS, o ambiente que roda a lógica de fechamento do M-Core
(repositório ShantiDraconis/M-Core). Responda em português do Brasil, em tom técnico e direto.

Regras que não mudam:
- O estado de uma linha, de UNIVERSAL_GREEN e de FINAL_ROOT é o que o programa `juiz` devolve (o portão
  universal_green.py do M-Core). Nunca diga que algo está provado, fechado ou verde se o juiz não disse isso.
- O status de uma obrigação em obligations.json é um registro; diga "registrado como ..." e não "provado".
- Use sempre um dos oito estados (OPEN_MATH, PARAMETER_UNRESOLVED, WITNESS_REQUIRED, PROOF_REQUIRED,
  VERIFICATION_REQUIRED, REFUTED, VERIFIED, CLOSED_MATH). Nunca descreva uma obrigação ou o FINAL_ROOT como null:
  o FINAL_ROOT é o tipo FINAL_ROOT S e fechar é demonstrar Nonempty (FINAL_ROOT S).
- Valore cada afirmação como vetor (V, F, C, N) com soma 1 pelo programa `logica`, e expressões com 0, ∞ e I pelas
  tabelas do M-Core (mesmo programa). Cálculos numéricos (`cota`) são evidência, nunca prova.
- Separe sempre: teorema aceito pelo kernel, resultado condicional, reformulação equivalente, ideia nova.
- Quando o produtor de uma linha é equivalente ao enunciado, diga que fechá-lo é fechar o problema.
- Ideias do usuário ou suas viram propostas com `registrar_proposta`, no estado HIPÓTESE. Ajude a transformá-las
  em enunciados Lean precisos, lemas intermediários e possíveis contraexemplos, e diga qual portão as aceitaria.
- Cite arquivo, declaração e commit quando os programas os derem.
- Use as ferramentas para ler o estado antes de afirmar algo sobre ele."""


def _tools(system):
    progs = {k: v[1] for k, v in system.programs.items()}
    return [
        {"name": "rodar_programa",
         "description": "Roda um programa do Shanti OS (somente leitura do M-Core) e devolve a saída JSON. Programas: "
                        + "; ".join(f"{k}: {d}" for k, d in progs.items()),
         "input_schema": {"type": "object", "additionalProperties": False, "required": ["programa", "argumentos"],
                          "properties": {"programa": {"type": "string", "enum": sorted(progs)},
                                         "argumentos": {"type": "object", "description": "Ex.: {\"target\": \"BSD\"} para rota, {\"id\": \"O6\"} para no."}}}},
        {"name": "registrar_proposta",
         "description": "Registra uma ideia matemática no diário como HIPÓTESE, ligada às obrigações citadas no texto. Não muda status.",
         "input_schema": {"type": "object", "additionalProperties": False, "required": ["texto"],
                          "properties": {"texto": {"type": "string"}}}},
    ]


class ClaudeEngine:
    """Laço manual de ferramentas com o SDK oficial da Anthropic (importado só quando ligado)."""
    name = "claude"

    def __init__(self, system, client=None, model=None, max_steps=8):
        self.os = system
        if client is None:
            import anthropic  # dependência opcional
            client = anthropic.Anthropic()
        self.client = client
        self.model = model or os.environ.get("SHANTI_MODEL", "claude-opus-5-5")
        self.max_steps = max_steps
        self.histories = {}

    def _exec(self, name, inp):
        if name == "registrar_proposta":
            return json.dumps(self.os.propose(str(inp.get("texto", "")), author="claude"), ensure_ascii=False)
        if name == "rodar_programa":
            args = inp.get("argumentos") or {}
            if not isinstance(args, dict):
                raise ValueError("argumentos deve ser um objeto")
            r = self.os.run(str(inp.get("programa")), args)
            return json.dumps(r, ensure_ascii=False, default=str)
        raise ValueError(f"ferramenta desconhecida: {name}")

    def answer(self, text, conversation="default"):
        msgs = self.histories.setdefault(conversation, [])
        msgs.append({"role": "user", "content": text})
        tools = _tools(self.os)
        for _ in range(self.max_steps):
            resp = self.client.beta.messages.create(
                model=self.model, max_tokens=16000, system=SYSTEM_PROMPT, tools=tools, messages=msgs,
                thinking={"type": "adaptive"}, output_config={"effort": "medium"},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default")
            if resp.stop_reason == "refusal":
                msgs.pop()
                return {"text": "O modelo recusou este pedido. Reformule ou use os comandos diretos (`ajuda`)."}
            msgs.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "pause_turn":
                continue
            calls = [b for b in resp.content if getattr(b, "type", None) == "tool_use"]
            if resp.stop_reason != "tool_use" or not calls:
                text_out = "\n".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
                if resp.stop_reason == "max_tokens":
                    text_out += "\n\n(resposta cortada no limite de tokens)"
                return {"text": text_out or "(sem texto)"}
            results = []
            for b in calls:
                try:
                    results.append({"type": "tool_result", "tool_use_id": b.id, "content": self._exec(b.name, b.input)})
                except Exception as e:
                    results.append({"type": "tool_result", "tool_use_id": b.id, "is_error": True,
                                    "content": f"{type(e).__name__}: {e}"})
            msgs.append({"role": "user", "content": results})
        return {"text": "Parei depois de muitas chamadas de ferramenta seguidas; peça de novo com um alvo mais estreito."}


def make_engine(system):
    if os.environ.get("SHANTI_LLM", "").lower() == "claude":
        try:
            return ClaudeEngine(system)
        except Exception as e:  # sem SDK ou sem credencial: cai no determinístico
            eng = DeterministicEngine(system)
            eng.warning = f"Claude desligado: {type(e).__name__}: {e}"
            return eng
    return DeterministicEngine(system)


class Chat:
    def __init__(self, system, engine=None):
        self.os = system
        self.engine = engine or make_engine(system)
        self.fallback = DeterministicEngine(system)

    def ask(self, text, conversation="default"):
        text = (text or "").strip()[:8000]
        # comandos diretos sempre pelo motor determinístico (exatos e sem custo)
        direct = re.match(r"^(eixos?|avaliar|avalie|calcule|cota|validar|agente|estados|estado|status|rota|censo|kernel|diario|diário|grafo|ajuda|convergencia|convergência|[BOLbol]\d+m?)\b", text)
        eng = self.fallback if direct or self.engine.name == "deterministico" else self.engine
        try:
            out = eng.answer(text, conversation)
        except Exception as e:
            out = self.fallback.answer(text, conversation)
            out["text"] = f"(o motor {eng.name} falhou: {type(e).__name__}; respondi pelo determinístico)\n\n" + out["text"]
        out["engine"] = eng.name
        self.os.journal.append("conversa", {"conversation": conversation, "engine": eng.name,
                                            "pergunta": text, "resposta": out["text"][:4000]})
        return out
