# WorldAdvisor

Consumidor inteligente do Game Copilot: processo Python separado que assina `game/profile_changed`, consulta a prosa da wiki via MCP e publica uma dica em pt-BR em `game/recommendations` com `source: "world-advisor"` e `evidence.wikiPage` apontando para uma página efetivamente lida. As regras determinísticas (`PlayerProfiler`, `ProgressionAdvisor`) não mudam e não conhecem LLM.

## Estrutura

- `src/world_advisor/`: modelos do contrato `game/#`, portas (`WikiRetriever`, `AdviceModel`, `EventBus`), regra `WorldAdvisor.advise` e adapters (MCP stdio, LangChain/OpenRouter, MQTT/paho).
- `tests/`: doubles de MCP, LLM e barramento — nenhuma chamada de rede na suíte.
- `__main__.py`: entrypoint `uv run --project agents/world-advisor agents/world-advisor`.

## Testes

```bash
cd agents/world-advisor
uv run pytest -q
```

Sem broker, servidor MCP, chave de API ou `.env`.

## Configuração

Na raiz do repositório:

```bash
cp agents/world-advisor/.env.example agents/world-advisor/.env
# preencher OPENROUTER_API_KEY no .env (nunca commitar)
```

| Variável | Default | Uso |
|---|---|---|
| `OPENROUTER_API_KEY` | — | credencial do OpenRouter |
| `WORLD_ADVISOR_MODEL` | `google/gemma-4-31b-it` | modelo via LangChain/`ChatOpenAI` (versão paga: a variante `:free` sofre 429 no pool upstream e os modelos free testados não honram o structured output) |
| `WORLD_ADVISOR_MAX_PAGES` | `3` | limite de páginas lidas por mudança de perfil |
| `MQTT_URL` | `mqtt://127.0.0.1:1883` | mesmo EMQX da demo |
| `WORLD_ADVISOR_ROOT` | descoberto por `openwiki/` | raiz do checkout para o MCP (`cwd`) |

## Demo: as duas origens na mesma fita

```bash
# terminal 1 — agente (inicie antes da fita)
uv run --project agents/world-advisor agents/world-advisor

# terminal 2 — observador opcional do barramento
./node_modules/.bin/mqttx sub -t 'game/#' -h 127.0.0.1 -p 1883

# terminal 3 — demo (o próprio Demo já abre um observador)
npm run demo -- fita=completionist
```

O console e o observador mostram `game/recommendations` de `progression-advisor` e de `world-advisor`. O agente publica no máximo uma dica por `(sessionId, perfil)`; se o modelo citar página fora do retrieval, se o MCP/LLM falhar ou se a chave estiver ausente, nenhuma recomendação é publicada. O retry é único (falha fechada).

A fita dura ~1,85 s em `speed=1`, enquanto uma chamada ao modelo pode levar alguns segundos. Para ver a dica do agente no próprio console da demo, rode `npm run demo -- fita=completionist speed=0.1` (ou mantenha o observador `mqttx sub` aberto depois que a demo terminar).

## Contrato na hora da publicação

O payload segue o envelope do `@nestjs/microservices` usado pelo restante de `game/#`:

```json
{
  "pattern": "game/recommendations",
  "data": {
    "type": "game/recommendations",
    "sessionId": "completionist-demo",
    "ts": 500,
    "data": {
      "source": "world-advisor",
      "profile": "completionist",
      "message": "dica em português do Brasil",
      "evidence": { "wikiPage": "openwiki/super-mario-world/...md", "events": ["game/profile_changed"] }
    }
  }
}
```

Ver [ADR-0002](../../docs/adr/0002-world-advisor-python-mcp.md) e a seção 2.5 de [`ARCHITECTURE.md`](../../ARCHITECTURE.md).
