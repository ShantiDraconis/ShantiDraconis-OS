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
        │                       validar · agente · cota · logica
        ├── judge.py            chama universal_green.compute e convergencia.py do próprio M-Core
        ├── graph.py            grafo bidirecional + índice de declarações Lean + auditoria salva
        ├── registry.py         registro único do M-Core (mcore.registro.v1): leitura e validação sem recompilar
        ├── cotas.py            cotas numéricas (O1m: D_N; B2: h⁻ e primos irregulares), saída com SHA-256
        ├── logica.py           álgebra do indeterminado (Estado7, mulTab/divTab do Lean) e vetores V/F/C/N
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

## Fonte dos estados

Se o registro único do M-Core existir (`registro/GLOBAL_STATE.json` na cópia, ou na revisão
`MCORE_REGISTRO_REF`), ele é a fonte do estado de cada obrigação, de cada linha e do FINAL_ROOT, com o vetor
V/F/C/N, a Falta parametrizada e o `CertValid`. `CLOSED_MATH` vindo do registro só é aceito se o juiz também
aceitar. Sem registro, o app deriva os estados como descrito acima. `validar` confere: nenhum valor nulo, só os
oito estados, cada entrada com o blob registrado, cada evidência de kernel com o mesmo sha256 da fonte auditada
(na revisão do registro e na cópia em uso) e nenhum CLOSED_MATH sem o juiz.

## Agente

`agente` roda `atk-kernel/mcnf/composicao.py` (comando `fechamento` do diretor) sobre repositórios git locais:
por linha, se fecha com ou sem prova externa, rotas restantes e premissas abertas das melhores rotas. A saída
completa fica em `data/agente/composicao-<sha>.json`. É leitura textual: candidatos para o kernel.

## Cotas

| Cota | Objeto | Script do M-Core | Conferência |
|---|---|---|---|
| `O1m` | `D_N` de Nyman–Beurling/Báez-Duarte (RH ⟺ D_N → 0) | `numerics/nb_gram.py` | erro = máx \|D_N(p) − D_N(p+10)\|; comparação com `dn_N1500_prec45.csv` |
| `B2` | h⁻(ℚ(ζ_p)) e primos irregulares (Kummer) | `numerics/classes_ciclotomicas.py hmenos` | aritmética exata; comparação com `hmenos_p300.csv` |

Toda cota é evidência numérica e não muda estado.

## Lógica V/F/C/N

| Regra | Fonte |
|---|---|
| valor = (V, F, C, N), soma 1: V = pró − c, F = contra − c, C = c = mín(pró, contra), N = 1 − máx | `convergencia.py`, `rel` |
| a ∧ b = (mín pró, máx contra) | `convergencia.py`, `conj` |
| ¬a troca pró e contra | `convergencia.py` (OPEN_MATH = ¬CLOSED_MATH) |
| a ∨ b = ¬(¬a ∧ ¬b) | derivada das duas regras acima |
| booleano só para vetor puro | `convergencia.py`, `final` |
| I = (½, ½): V = F = 0, C = N = ½ | lote 003 (retorno de worker ainda não verificado no M-Core) |
| estado → vetor | campo `vetor` do registro único |

## Eixos

Cada problema tem o seu eixo e todos coexistem: o estado global é o produto de 7 bireticulados V/F/C/N
(`eixos`), um vetor por linha, com ∧, ∨ e ¬ aplicados eixo a eixo (`axes_op`). O encontro dos 7 eixos (∧) é o
que a condição `statement` de `VERIFIED_INDEX` exige. Um eixo só influencia outro por aresta cruzada provada:
a matriz 7×7 de `atk-kernel/mcnf/grafo.py` (execução `grafo-*.json`, na cópia ou em `MCORE_GRAFO_REF`) lista as
arestas entre problemas; enquanto o estado da célula for textual e não verificado, o acoplamento é zero e os
eixos são independentes.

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
