# WorldAdvisor

Consumidor inteligente do Game Copilot. Assina `game/profile_changed`, consulta a prosa da wiki via MCP e publica uma dica em `game/recommendations` com `source: "world-advisor"` e `evidence.wikiPage`.

> Status: scaffold da etapa 08 (ticket #39). Os adapters de MQTT, MCP e OpenRouter entram no ticket #40.

## Estrutura

- `src/world_advisor/`: portas, modelos e regra do agente.
- `tests/`: doubles de MCP, LLM e barramento — nenhuma chamada de rede.

## Testes

```bash
cd agents/world-advisor
uv run pytest -q
```

A suíte não exige broker, servidor MCP, chave de API nem `.env`.

## Configuração (runtime, ticket #40)

Copie `.env.example` para `.env` e preencha `OPENROUTER_API_KEY`. Nunca commite a chave.
