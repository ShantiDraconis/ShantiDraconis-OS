# Arquitetura do Shanti OS (v0.1)

## Camadas

```
interface web (web/)            Painel · Conversa · Grafo · Processos · Diário
        │ HTTP JSON
servidor (shanti_os/server.py)  /api/estado /api/rota /api/no /api/grafo /api/convergencia
        │                       /api/programas[/rodar] /api/conversa /api/propostas /api/diario
conversa (shanti_os/chat.py)    motor determinístico (padrão) · motor Claude (opcional, ferramentas só leitura)
        │
sistema (shanti_os/system.py)   programas = processos com pid, entradas, saída, sha256 da saída
        │                       juiz · convergencia · grafo · no · rota · censo · kernel · diario
        ├── judge.py            chama universal_green.compute e convergencia.py do próprio M-Core
        ├── graph.py            grafo bidirecional + índice de declarações Lean + auditoria salva
        ├── journal.py          diário JSONL encadeado por SHA-256
        └── source.py           cópia do M-Core: commit, branch, blob git de cada arquivo
                │
        M-Core (somente leitura): atk-kernel/scripts/{terminal_gates,obligations}.json, universal_green.py,
                                  atk-kernel/mcnf/convergencia.py, atk-kernel/ATK/**.lean,
                                  atk-kernel/audits/auditoria_axiomas.tsv, terminal-templates/
```

## Regras de verdade

1. **Fechado (`CLOSED_MATH`)** só quando `universal_green.compute` devolve `green = true` para a linha. Isso exige o portão
   compilado (`reports/file_status.txt` = OK), enunciado literal sem hipóteses, `#print axioms` só com
   `propext`, `Classical.choice`, `Quot.sound`, sem `sorry`/`admit`/`axiom` e o tipo elaborado igual ao
   enunciado oficial.
2. Sem a saída de compilação do kernel, o juiz responde "não compilou" mesmo quando o arquivo do portão
   existe; a interface diz que o kernel não rodou neste ambiente, não que a matemática falhou.
3. O status em `obligations.json` é exibido como registro. A auditoria de axiomas salva
   (`auditoria_axiomas.tsv`) aparece como evidência salva, não reexecutada.
4. Quando o produtor de uma linha é equivalente ao enunciado (ex.: `ATK.NecessidadeRH.rh_iff_DN` para RH),
   a rota avisa que fechar o produtor é fechar o problema.
5. Propostas entram no diário como `HIPOTESE` e não mudam nenhum status.
6. Nada aqui emite certificado, escreve no M-Core ou dispara workflow.

## Estados (sem null)

Nenhuma obrigação nem o FINAL_ROOT aparecem como null. Cada uma tem um de oito estados
(`shanti_os/states.py`):

| Estado | Quando o app o usa |
|---|---|
| `CLOSED_MATH` | só quando o juiz aceita: linha verde, ou FINAL_ROOT calculado por `universal_green.py` |
| `REFUTED` | só quando o portão de refutação do juiz aceita |
| `VERIFIED` | registro diz fechada e o teorema de prova tem auditoria salva só com axiomas padrão |
| `VERIFICATION_REQUIRED` | registro diz fechada sem auditoria salva; ou o portão da linha (sem prova externa) existe e não há certificado salvo nem saída de compilação |
| `PROOF_REQUIRED` | ponte publicada não formalizada, resultado parcial, portão terminal ausente, ou portão que importa prova externa (`import Main`, `Theorems.`, `FLT`, `GRH`, pela regra `EXTERNO` de `atk-kernel/mcnf/composicao.py`), mesmo que o kernel já o tenha aceitado |
| `PARAMETER_UNRESOLVED` | o objeto que a obrigação exige não existe ainda (`NAO_EXISTE_NA_MATHLIB`) ou o registro não reconhece o status |
| `OPEN_MATH` | produtor registrado como matemática em aberto |
| `WITNESS_REQUIRED` | FINAL_ROOT enquanto `Nonempty (FINAL_ROOT S)` não foi demonstrado |

Evidência de kernel já existente é lida sem recompilar: `atk-kernel/audits/<linha>_portao_certificado.json`
(data, Lean, Mathlib, commit base, axiomas do teorema do portão, prova externa usada). Prova externa não fecha
linha (decisão do usuário de 21/12/2026); o painel mostra a aceitação do kernel e o motivo.

O FINAL_ROOT é o tipo `ATK.FinalRootSpec.FINAL_ROOT S = { I : UniversalIndex S // VERIFIED_INDEX I }`;
fechar é demonstrar `Nonempty (FINAL_ROOT S)`, e `ATK.FinalRootSpec.final_root_nonempty_iff` diz que isso
equivale aos metadados mais os oito produtores. Se o registro trouxer um estado explícito no campo `state`
(ou `estado_final_root`), ele é usado, exceto `CLOSED_MATH` e `REFUTED`, que só o juiz confirma. Para os
vetores V/F/C/N: `VERIFIED` e `CLOSED_MATH` contam como V, `REFUTED` como F, os demais como N.

## Grafo bidirecional

Nós: `FINAL_ROOT`, portões (`CLOSED_MATH`, `VERDE_FIEL`), 7 linhas, pontes (B*), produtores (O*), ligações
(L*) e declarações Lean. Arestas descem da raiz até as declarações; `closure(no, "down")` dá as dependências
transitivas e `closure(no, "up")` tudo o que depende do nó. Cada declaração tem arquivo, linha, SHA do blob e
link para o commit exato no GitHub.

## Reprodutibilidade

Toda execução grava no diário: programa, argumentos, commit do M-Core e SHA-256 da saída. A avaliação do juiz
traz a proveniência dos três arquivos de entrada (`terminal_gates.json`, `obligations.json`,
`universal_green.py`) e um `output_sha256`. Com o mesmo commit, a mesma saída.

## Próximos passos possíveis

- Ligar o kernel: rodar a compilação do M-Core (gera `atk-kernel/reports/`) num ambiente com Lean e Mathlib
  e apontar `MCORE_PATH` para essa cópia; aí o juiz passa a aceitar ou recusar cada portão de verdade.
- Ler vários repositórios e branches (o diretor `shanti_director.mjs scan` já compara refs) e mostrar o
  conteúdo Lean novo por branch.
- Transformar uma proposta em arquivo Lean de rascunho numa branch do M-Core, para o kernel julgar.
- Hospedagem (Replit, Railway ou Cloudflare) quando você decidir.
