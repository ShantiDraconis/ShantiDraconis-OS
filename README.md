# Shanti OS

Ambiente que carrega e roda a lógica de fechamento do M-Core (`ShantiDraconis/M-Core`) e oferece uma
interface de conversa para explorar o estado do FINAL_ROOT, as obrigações e propor avanços.

Para que serve:
- **validar o M-Core e o agente Shanti Draconis**: o juiz `universal_green.py`, o registro único
  (`registro/GLOBAL_STATE.json`) conferido contra as fontes, e a composição de rotas do agente;
- **ajudar os agentes a rodar e a calcular as cotas**: cálculo numérico reproduzível das cotas dos produtores
  (parâmetros, precisão, erro, comparação com as tabelas do M-Core, SHA-256);
- **raciocinar na álgebra do indeterminado**: estados de comportamento com `I = 0/0` e valores (V, F, C, N).

- **Juiz único:** o estado de cada linha, de `UNIVERSAL_GREEN` e de `FINAL_ROOT` é o que o portão
  `atk-kernel/scripts/universal_green.py` do M-Core devolve. O Shanti OS chama esse portão; não tem lógica
  própria de fechamento e não marca nada como provado.
- **Registro ≠ prova:** o status em `obligations.json` aparece sempre como "registrado".
- **Proveniência:** cada nó aponta para repositório, commit, arquivo, linha e SHA do blob git.
- **Diário encadeado:** execuções, propostas e conversas ficam num JSONL em que cada entrada guarda o hash
  da anterior; `diário` verifica a cadeia.
- **Sem dependências:** Python 3.10+ só com a biblioteca padrão. O motor de conversa com Claude é opcional.

## Rodar

```bash
git clone --depth 1 https://github.com/ShantiDraconis/M-Core vendor/m-core
MCORE_PATH=vendor/m-core python3 -m shanti_os.server
# abre em http://127.0.0.1:8000
```

Variáveis:

| Variável | Padrão | Uso |
|---|---|---|
| `MCORE_PATH` | `./vendor/m-core` | cópia do M-Core a ler |
| `MCORE_AUTOCLONE` | — | `1` clona `MCORE_REPO` em `MCORE_REF` se `MCORE_PATH` não existir |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | endereço do servidor |
| `SHANTI_DATA` | `./data` | onde fica o diário (`journal.jsonl`) |
| `SHANTI_TOKEN` | — | se definido, as rotas POST exigem o cabeçalho `X-Shanti-Token` |
| `MCORE_REGISTRO_REF` | — | revisão git de onde ler `registro/GLOBAL_STATE.json` quando ele ainda não está na cópia (ex.: a branch do PR que o gerou) |
| `MCORE_GRAFO_REF` | — | revisão git de onde ler a matriz 7×7 entre problemas (`atk-kernel/mcnf/execucoes/grafo-*.json`) |
| `SHANTI_LLM` | — | `claude` liga o motor de conversa com Claude (precisa do pacote `anthropic` e de credencial: `ant auth login` ou `ANTHROPIC_API_KEY`; é cobrado por uso) |
| `SHANTI_MODEL` | `claude-opus-5-5` | modelo do motor Claude |

Não exponha o servidor na internet sem `SHANTI_TOKEN` e HTTPS na frente.

### Contêiner (Railway ou outro)

O `Dockerfile` instala só `git`, copia `shanti_os/` e `web/`, e ao iniciar clona o M-Core (`MCORE_REF`, padrão
`main`) em `/tmp/m-core`. O diário fica em `/tmp/shanti-data` e some quando o contêiner reinicia. A porta vem de
`PORT`. Defina `SHANTI_TOKEN` antes de dar um endereço público ao serviço.

## Testes

```bash
python3 -m unittest discover -s tests -v                       # com um M-Core de teste
MCORE_PATH=vendor/m-core python3 -m unittest discover -s tests # inclui o teste contra o M-Core real
```

## Conversa

`estado` · `rota FINAL_ROOT` · `o que falta para BSD` · `O6` · `convergência` · `censo` · `kernel` ·
`eixos` · `avaliar 0/0` · `avaliar O1m ∧ B1` · `cota O1m 200 45` · `cota B2 300` · `validar` · `agente` ·
`proponho: ...` · `diário` · `ajuda`. Com `SHANTI_LLM=claude`, perguntas abertas vão para o Claude, que só lê o
M-Core pelos mesmos programas e só registra propostas como HIPÓTESE.

## Raciocínio na álgebra do indeterminado: o que faz e o que não faz

Faz: avalia expressões com `0`, `finito`, `±∞`, `oscila`, `I` e `fora` pelas tabelas `mulTab`/`divTab` lidas
do próprio Lean do M-Core (`ATK/IndeterminacyStates.lean`, correção provada em `mulTab_correta` e
`divTab_correta`), e avalia proposições sobre as obrigações como vetores (V, F, C, N) com soma 1, nas regras do
`convergencia.py` (verdadeiro, falso, coexistente e nada ao mesmo tempo). Cada passo cita a linha do Lean ou a
regra usada.

Não faz: não decide matemática aberta, não emite certificado e não dá ao sistema vontade, livre-arbítrio ou
ética. É uma semântica formal aplicada mecanicamente. Um valor só vira booleano quando o vetor é puro.

Arquitetura: [docs/ARQUITETURA.md](docs/ARQUITETURA.md).
