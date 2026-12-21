"""Estados das obrigações do FINAL_ROOT. Nenhuma obrigação é exibida como null.

Os oito estados (regra do usuário, 21/12/2026):
  OPEN_MATH              obrigação matemática aberta
  PARAMETER_UNRESOLVED   parâmetro ainda não determinado (ex.: o modelo que a ligação exige não existe)
  WITNESS_REQUIRED       testemunha a construir (ex.: habitante de FINAL_ROOT S)
  PROOF_REQUIRED         demonstração necessária
  VERIFICATION_REQUIRED  verificação pendente (há prova ou portão, falta o kernel confirmar aqui)
  REFUTED                refutação demonstrada (só pelo portão de refutação do juiz)
  VERIFIED               resultado verificado (teorema com auditoria de axiomas padrão salva)
  CLOSED_MATH            fechamento certificado (só pelo juiz: linha verde ou FINAL_ROOT calculado)

Precedência: se o registro (obligations.json) já trouxer um destes estados no campo `state` ou
`estado_final_root`, ele é usado; CLOSED_MATH e REFUTED, porém, só valem quando o juiz os confirma.

Coerência com os vetores V/F/C/N do convergencia.py: VERIFIED e CLOSED_MATH correspondem a V = 100;
REFUTED a F = 100; os demais a N (nada decidido).
"""

STATES = ("OPEN_MATH", "PARAMETER_UNRESOLVED", "WITNESS_REQUIRED", "PROOF_REQUIRED",
          "VERIFICATION_REQUIRED", "REFUTED", "VERIFIED", "CLOSED_MATH")

MEANING = {
    "OPEN_MATH": "obrigação matemática aberta",
    "PARAMETER_UNRESOLVED": "parâmetro ainda não determinado",
    "WITNESS_REQUIRED": "testemunha a construir",
    "PROOF_REQUIRED": "demonstração necessária",
    "VERIFICATION_REQUIRED": "verificação pendente",
    "REFUTED": "refutação demonstrada",
    "VERIFIED": "resultado verificado",
    "CLOSED_MATH": "fechamento matemático certificado",
}

VECTOR = {"VERIFIED": "V", "CLOSED_MATH": "V", "REFUTED": "F"}  # o resto é N

# status do registro → estado (antes de olhar evidência)
REGISTRY_MAP = {
    "OPEN_MATH": "OPEN_MATH",
    "PUBLICADA_NAO_FORMALIZADA": "PROOF_REQUIRED",
    "PARCIAL_NO_MODELO_DO_LANE": "PROOF_REQUIRED",
    "PARTE_DO_POSTO_NO_KERNEL": "PROOF_REQUIRED",
    "NAO_EXISTE_NA_MATHLIB": "PARAMETER_UNRESOLVED",
}
CLOSED_REGISTRY = {"CLOSED", "PROVADA_NO_KERNEL"}


def obligation_state(entry, saved_audit=None):
    """Estado de uma ponte/produtor/ligação a partir do registro e da auditoria salva.

    Devolve (estado, motivo). Nunca devolve None.
    """
    entry = entry or {}
    explicit = entry.get("state") or entry.get("estado_final_root")
    if explicit in STATES and explicit not in ("CLOSED_MATH", "REFUTED"):
        return explicit, "estado declarado no registro"
    st = entry.get("registered_status") or entry.get("status")
    if st in CLOSED_REGISTRY:
        proof = entry.get("proof_theorem")
        if proof and saved_audit and saved_audit.get("standard_only") and saved_audit.get("result") == "OK":
            return "VERIFIED", f"{proof} com auditoria salva só com axiomas padrão (não reexecutada aqui)"
        return "VERIFICATION_REQUIRED", ("registrado como fechado, sem auditoria salva do teorema de prova"
                                         if proof else "registrado como fechado, sem teorema de prova indicado")
    if st in REGISTRY_MAP:
        return REGISTRY_MAP[st], f"registro: {st}"
    return "PARAMETER_UNRESOLVED", f"status do registro não reconhecido ({st or 'ausente'})"


def line_state(judge_line):
    """Estado de uma linha a partir do juiz (universal_green.py) e da evidência salva. Devolve (estado, motivo).

    Regra do usuário (21/12/2026): prova externa (grh-lean, FLT etc.) não fecha linha. Um portão que importa
    prova externa fica PROOF_REQUIRED, mesmo que o kernel o tenha aceitado: falta a rota interna.
    """
    ext = judge_line.get("external_proof")
    ev = judge_line.get("saved_kernel_evidence")
    if judge_line["estado_juiz"] == "REFUTADA":
        return "REFUTED", "refutação aceita pelo juiz"
    if ext:
        why = f"o portão importa prova externa ({', '.join(ext['imports'])}); pela regra de 21/12 ela não fecha a linha"
        if ev and ev.get("gate_theorem_axioms") is not None:
            xp = ev.get("external_proof") or {}
            why = (f"o kernel já aceitou o portão em {ev.get('issued_at')} ({ev.get('build_result')}, axiomas "
                   f"{ev['gate_theorem_axioms']}, base M-Core {(ev.get('base_mcore') or {}).get('commit', '?')[:10]}), "
                   f"mas a prova vem de {xp.get('repo', 'repositório externo')}@{str(xp.get('rev', '?'))[:10]}; "
                   "pela regra de 21/12 prova externa não fecha a linha: falta a rota interna")
        return "PROOF_REQUIRED", why
    if judge_line["estado_juiz"] == "PROVADA" and judge_line["state"] == "FECHADA":
        return "CLOSED_MATH", "portão aceito pelo juiz"
    g = judge_line["gate"]
    if g.get("present"):
        if ev and ev.get("gate_theorem_axioms") is not None:
            return "VERIFIED", (f"certificado salvo de {ev.get('issued_at')} com axiomas {ev['gate_theorem_axioms']}; "
                                "o juiz só dá CLOSED_MATH com a saída de compilação presente")
        return "VERIFICATION_REQUIRED", "portão presente; o kernel não confirmou neste ambiente"
    return "PROOF_REQUIRED", "portão terminal ausente"


def final_root_state(summary, lines_states, gate_present):
    """FINAL_ROOT é o tipo FINAL_ROOT S; fechar é demonstrar Nonempty (FINAL_ROOT S)."""
    if summary.get("FINAL_ROOT"):
        return {"state": "CLOSED_MATH", "certificate_sha256": summary["FINAL_ROOT"],
                "statement": "Nonempty (FINAL_ROOT S)", "demonstrated": True}
    missing = [k for k, v in lines_states.items() if v != "CLOSED_MATH"]
    return {"state": "WITNESS_REQUIRED", "certificate_sha256": None,
            "statement": "Nonempty (FINAL_ROOT S)", "demonstrated": False,
            "missing_lines": missing, "closed_math_gate_present": gate_present,
            "text": "Nonempty (FINAL_ROOT S) ainda não demonstrado: falta a testemunha ⟨I, v⟩ "
                    f"({len(missing)} de {len(lines_states)} linhas sem fechamento certificado)."}
