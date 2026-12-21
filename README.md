# Shanti OS

Ambiente que carrega e roda a lógica de fechamento do M-Core (`ShantiDraconis/M-Core`) e oferece uma
interface de conversa para explorar o estado do FINAL_ROOT, as obrigações e propor avanços.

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
| `SHANTI_LLM` | — | `claude` liga o motor de conversa com Claude (precisa do pacote `anthropic` e de credencial: `ant auth login` ou `ANTHROPIC_API_KEY`; é cobrado por uso) |
| `SHANTI_MODEL` | `claude-opus-5-5` | modelo do motor Claude |

Não exponha o servidor na internet sem `SHANTI_TOKEN` e HTTPS na frente.

## Testes

```bash
python3 -m unittest discover -s tests -v                       # com um M-Core de teste
MCORE_PATH=vendor/m-core python3 -m unittest discover -s tests # inclui o teste contra o M-Core real
```

## Conversa

`estado` · `rota FINAL_ROOT` · `o que falta para BSD` · `O6` · `convergência` · `censo` · `kernel` ·
`proponho: ...` · `diário` · `ajuda`. Com `SHANTI_LLM=claude`, perguntas abertas vão para o Claude, que só lê o
M-Core pelos mesmos programas e só registra propostas como HIPÓTESE.

Arquitetura: [docs/ARQUITETURA.md](docs/ARQUITETURA.md).
