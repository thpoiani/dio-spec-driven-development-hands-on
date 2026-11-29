# ARCHITECTURE · Game Copilot

> Arquitetura e componentes do sistema. Escopo e decisões em [SCOPE.md](./SCOPE.md).
> Stack: TypeScript strict · Vitest · OpenWiki (OKF v0.2) · OpenCode + Skills do Matt Pocock como processo de desenvolvimento.

## 1. Visão geral

```mermaid
flowchart TD
    subgraph Sim ["Playthrough (simulação do jogo)"]
        PR["playthrough-runner<br/>lê uma fita de eventos e publica"]
    end

    subgraph Broker ["EMQX 5 — podman compose (sem credenciais)"]
        B["MQTT broker<br/>tópicos game/# · QoS 1"]
    end

    EB["MqttEventBus = contrato EventBusService<br/>publish → ClientProxy.emit · subscribe ← @EventPattern('game/#')"]

    subgraph Consumers ["Consumidores"]
        PP["PlayerProfiler<br/>regras · determinístico"]
        PA["ProgressionAdvisor<br/>regras · determinístico"]
        WA["WorldAdvisor<br/>Python · LLM · processo separado"]
    end

    subgraph KB ["Base de conhecimento — camada única"]
        W["openwiki/ (OKF v0.2)<br/>frontmatter = dado · prosa = texto"]
        L["knowledge-loader<br/>frontmatter → índice em memória"]
    end

    subgraph Out ["Saída"]
        UI["console-ui<br/>assina game/recommendations"]
    end

    PR --> EB
    EB -->|publish| B
    B -->|@EventPattern 'game/#'| EB
    EB -->|telemetria| PP
    EB -->|telemetria| PA
    EB -->|profile_changed| WA
    W --> L
    L -->|KnowledgeIndex| PA
    W -->|openwiki_search / openwiki_read| WA
    PP -->|"publica game/profile_changed"| EB
    PA -->|"publica game/recommendations"| EB
    WA -->|"publica game/recommendations"| EB
    EB --> UI
```

Princípios:

- **Um só contrato de evento** governa os consumidores — a spec define o evento; o transporte é substituível sem tocar nas regras.
- **Determinismo onde importa**: profiler e progression advisor são agregação/regras (testáveis, instantâneos).
- **A wiki é a única fonte de conhecimento**: o frontmatter OKF alimenta o motor; a prosa alimenta a leitura rica. Não existe `graph.ts` paralelo (impossível haver drift entre as camadas).

## 2. Componentes do sistema

### 2.1 `playthrough-runner` (a "fita" do jogo)

- Lê uma fita JSON (`src/game/fitas/<perfil>.json`) com `delayMs`, `topic` e `data`, e publica cada entrada no `EventBus` com o `ts` acumulado da sessão, respeitando `delayMs ÷ speed`. Cada publicação é drenada antes da próxima para preservar a ordem observável.
- Representa o "jogo rodando" — no mundo real, seria o componente que captura a telemetria da tela de jogo (fora de escopo).
- 3 fitas oficiais: `casual.json`, `completionist.json`, `speedrunner.json` (§6).

### 2.2 `event-bus` (a seam do sistema)

- **Contrato abstrato `EventBusService`**: `publish(event)` (o tópico é `event.type`), `subscribe(topic, handler)` e `drain(): Promise<void>`, tipados por evento. É o que os consumidores injetam.
- **`MqttEventBus`**: única implementação de runtime, resolvida por `EventBusModule` via `useClass`. `publish` usa `ClientProxy.emit` com `MqttRecordBuilder.setQoS(1)`; `deliver` entrega as mensagens recebidas pela ponte `@EventPattern("game/#", { qos: 1 })`; `drain` espera os acks e um curto silêncio (timeout 2s) antes do `app.close()`.
- **Double de teste**: `tests/helpers/event-bus-double.ts` implementa o mesmo contrato de forma síncrona. Não existe transporte in-memory no runtime — a CI roda sem broker.
- Detalhes e alternativas em [ADR-0001](./docs/adr/0001-mqtt-emqx.md).

### 2.3 `player-profiler` (determinístico)

- Assina a telemetria, mantém o estado do jogador e **publica `game/profile_changed`** quando a inferência muda.
- Perfis: `casual`, `completionist`, `speedrunner`. Sinais (todos derivados dos eventos + timestamps):

| Perfil | Sinais de inferência |
|---|---|
| `casual` | Poucas áreas visitadas; níveis concluídos sem secret exits; longos intervalos entre eventos; `inventory_opened` frequente (consulta mais do que coleta) |
| `completionist` | Dragon Coins e secret exits frequentes; `inventory_opened` para inspecionar; revisita áreas; coleta power-ups variados |
| `speedrunner` | Deltas curtos `level_started → level_completed`; direto ao castelo/objetivo; quase nenhum desvio nem secret exit; volume alto de eventos por minuto |

- A inferência é **agregação com regras declaradas** ( thresholds simples, ordenados por força do sinal) — o perfil não é decidido por LLM.

### 2.4 `progression-advisor` (determinístico)

- Assina telemetria + `game/profile_changed`, consulta o `KnowledgeIndex` e publica em `game/recommendations`.
- Regras típicas (v1):
  - **Próximo objetivo por perfil**: casual → próximo castelo no caminho principal; completionist → segredo faltante na área atual; speedrunner → rota mais curta até o próximo boss.
  - **Gating detectado**: chegou numa área cujo acesso depende de Switch Palace/saída secreta não concluída → recomenda concluir o pré-requisito (o *momento da demo*: Forest of Illusion, §6).
  - **Power-up**: antes de `boss_engaged`, sugere o power-up certo se o inventário não o tem (ex.: Cape Feather para castelo).

### 2.5 `world-advisor` (agente Python, fora do caminho determinístico)

- Processo separado em `agents/world-advisor/`, conectado ao mesmo EMQX. Assina **somente** `game/profile_changed` — telemetria não dispara o agente.
- Retrieval da prosa da wiki via MCP stdio (`openwiki mcp --host opencode`): `openwiki_search` no escopo `super-mario-world` e `openwiki_read` de até `WORLD_ADVISOR_MAX_PAGES` páginas/seções.
- `AdviceModel` usa LangChain/`ChatOpenAI` sobre OpenRouter (`google/gemma-4-31b-it:free` por default) com structured output Pydantic (`message` + `wikiPage`) e prompt em pt-BR.
- Publica `game/recommendations` com `source: "world-advisor"`, `evidence.wikiPage` **exatamente igual** a uma página lida no retrieval e `events: ["game/profile_changed"]`. Página inventada, retrieval/LLM falhando ou perfil repetido na sessão (dedupe em memória por `(sessionId, profile)`) → **não publica** (falha fechada, no máximo um retry).
- As regras de `PlayerProfiler` e `ProgressionAdvisor` não conhecem LLM, MCP nem o agente: o contrato de eventos é a única interface entre eles.

### 2.6 `knowledge-loader` + `openwiki/` (a camada de conhecimento)

- **`openwiki/`**: a base de conhecimento dos **jogos**, no formato **OKF v0.2** (markdown com frontmatter estruturado + evidências), commitada no repo e **organizada por título do jogo** (`openwiki/<game-slug>/` — ex.: `super-mario-world/`). Jogo novo no futuro = pasta nova com o schema do jogo; os advisors consomem a wiki sem saber de qual jogo. Gerada/curada a partir de detonados (autoria com OpenCode + OpenWiki — offline, pré-gravação). **A wiki contém apenas conhecimento de jogo** — a documentação do projeto vive nos docs da raiz (`SCOPE.md`, `ARCHITECTURE.md`, `AGENTS.md`).
- Exemplo de página de nível:

```markdown
---
type: level
id: forest-of-illusion-4
name: Forest of Illusion 4
area: forest-of-illusion
kind: main
exits:
  - kind: normal
    goes-to: forest-of-illusion-3
  - kind: secret
    goes-to: forest-secret-area
    requirement: keyhole
prerequisites: [forest-of-illusion-2]
rewards: [dragon-coin]
boss: false
---
Atrás do bloco "!" há uma keyhole escondida...
```

- **`knowledge-loader`**: varre `openwiki/`, faz parse do frontmatter e monta o **`KnowledgeIndex`** em memória (áreas, níveis, exits, pré-requisitos, recompensas, power-ups). É o que o `ProgressionAdvisor` consulta — determinístico e testável.
- **`INSTRUCTIONS.md`/schema da wiki** (regras do OpenWiki) é a **spec da base**: define os tipos de página (`area`, `level`, `power-up`, `boss`, `switch-palace`) e os campos obrigatórios do frontmatter. O corpo em prosa é a leitura rica do conteúdo.
- **`openwiki visualize`** gera o grafo interativo do mundo — material do slide.

### 2.7 `console-ui`

- Assina `game/recommendations` e imprime formatado, marcando a origem:

```text
[12,4s] area_entered  forest-of-illusion
  ▸ ProgressionAdvisor (perfil: casual)
    Você está dando voltas na Forest of Illusion. A saída para o próximo mundo
    é o secret exit da Forest of Illusion 4.
    Procure a keyhole atrás do bloco "!" — leve a Cape Feather para atravessar
    a área alta sem tomar dano.
```

### 2.8 Infra (MQTT)

- **`compose.yaml`**: `emqx/emqx:5`, somente a porta `1883:1883`, healthcheck via `emqx_ctl status`. Sem usuário, senha ou dashboard exposto; conexões anônimas.
- **`npm run broker:up` / `broker:down`**: `podman compose up -d` / `down` (scripts npm); `npm run demo` sobe o broker automaticamente.
- **`src/infrastructure/mqtt/mqtt-config.ts`**: `MQTT_URL` (padrão `mqtt://127.0.0.1:1883`, sobreponível por env), opções do microserviço (`subscribeOptions.qos = 1`, graceful shutdown).
- **`src/infrastructure/mqtt/broker.ts`**: espera a porta abrir, inicia o observador `mqttx sub -t 'game/#'` (devDependency `mqttx-cli`) e **só libera a publicação depois do `Subscribed to game/#`**; o CLI é lento para iniciar e sem essa sincronização a fita passaria antes da subscrição.
- **`npm start`**: microserviço MQTT puro (`NestFactory.createMicroservice`), sem adapter HTTP; exige broker já rodando.
- **Payload no broker**: envelope Nest `{ pattern, data: { type, sessionId, ts, data } }` — o consumidor vê apenas o envelope interno.

## 3. Estrutura de pastas (NestJS com camadas DDD)

```text
dio-spec-driven-development-hands-on/
├── package.json / tsconfig.json / vitest.config.ts / compose.yaml
├── AGENTS.md / CODING_STANDARDS.md / GLOSSARY.md / docs/adr/ / docs/agents/
├── docs/openwiki-setup.md           # guia de setup da base de conhecimento
├── knowledge/sources/               # digests das fontes (detonado, SM Wiki)
├── openwiki/                        # base de conhecimento dos jogos (OKF v0.2)
│   ├── INSTRUCTIONS.md              # brief: apenas conhecimento de jogo, multi-jogo
│   ├── quickstart.md                # índice dos jogos + retrieval
│   └── super-mario-world/           # um jogo por pasta (slug do título)
│       ├── schema.md                # tipos de página e campos do jogo
│       ├── world-map.md             # esqueleto curado + gating
│       ├── areas/ · levels/ · power-ups/ · bosses/ · switch-palaces/
│       └── index.md
├── .github/workflows/ci.yml         # CI: typecheck + test + check:wiki
└── src/
    ├── domain/                      # PURO, sem Nest — entidades e regras
    │   ├── events/                  # os 7 tópicos canônicos + envelope
    │   ├── profiler/                # regras de inferência de perfil (funções puras)
    │   └── progression/             # regras de progressão (sobre o KnowledgeIndex)
    ├── application/                 # Nest services (orquestração)
    │   ├── event-bus/               # contrato abstrato + MqttEventBus + ponte @EventPattern
    │   ├── profiler/                # PlayerProfiler service
    │   └── advisor/                 # ProgressionAdvisor service
    ├── infrastructure/              # adapters
    │   ├── knowledge/               # loader OKF → KnowledgeIndex
    │   └── mqtt/                    # config do microserviço + lifecycle do broker/MQTTX
    ├── game/                        # playthrough-runner: as 3 fitas de eventos
    └── presentation/                # console-ui
├── scripts/check-wiki.mjs           # validador do schema da wiki (CI)
└── tests/                           # suíte (vitest) + helpers/ (double do EventBus)
```

## 4. Contratos

### 4.1 Eventos de telemetria (publicados em `game/telemetry/<tipo>`)

| Tipo | Payload (`data`) | Notas |
|---|---|---|
| `area_entered` | `{ area: AreaId }` | areas: `yoshis-island`, `donut-plains`, `forest-of-illusion`, `chocolate-island`, `valley-of-bowser`, `star-road`, `special-zone` |
| `level_started` | `{ level: LevelId }` | |
| `level_completed` | `{ level: LevelId, exit: "normal" \| "secret" \| "keyhole", durationMs: number }` | `durationMs` alimenta o sinal de speedrunner |
| `inventory_opened` | `{ reason: "check" \| "collect" }` | sinal de perfil |
| `boss_engaged` | `{ boss: BossId, level: LevelId }` | castelos/fortalezas |

Envelope comum de todo evento: `{ type, sessionId, ts, data }`. No fio MQTT, `@nestjs/microservices` o transporta como `{ pattern: event.type, data: event }` (`ClientProxy.emit`); o adaptador Python do `WorldAdvisor` desembrulha esse envelope ao receber e o reconstrói ao publicar — é o que faz a ponte `@EventPattern("game/#")` entregar a recomendação ao console.

### 4.2 Eventos derivados

| Tópico | Publicado por | Payload |
|---|---|---|
| `game/profile_changed` | PlayerProfiler | `{ profile: "casual" \| "completionist" \| "speedrunner", confidence: number, signals: string[] }` |
| `game/recommendations` | ProgressionAdvisor | `{ source: "progression-advisor", profile, message: string, evidence: { wikiPage: string, events?: string[] } }` |
| `game/recommendations` | WorldAdvisor | `{ source: "world-advisor", profile, message: string (pt-BR), evidence: { wikiPage: string, events?: string[] } }` — `wikiPage` é a página lida via MCP |

### 4.3 Glossário (semilla para o `GLOSSARY.md` das skills)

- **Fita de playthrough**: sequência de eventos que simula uma sessão de jogo.
- **Telemetria de gameplay**: os eventos publicados pelo jogo no broker.
- **Gating**: pré-requisito que bloqueia acesso (Switch Palace, keyhole, boss derrotado).
- **Secret exit / keyhole**: saída alternativa de uma fase (alimenta completionist e Star Road).
- **Switch Palace**: ativa blocos "!" que desbloqueiam caminhos.
- *Avoid*: "quest" (Mario tem fases/objetivos, não quests), "batalha" (boss_engaged), "grafo tipado" (a wiki é a única camada).

## 5. Mundo de Super Mario World (esqueleto curado)

> **Fontes**: detonado **PC do Paulo** (PT-BR, ingestão primária) + **Super Mario Wiki** (validação canônica do gating — página *Secret exit*). Escolha registrada no Ticket #2 da etapa 01.
>
> | Fonte | Uso | Link |
> |---|---|---|
> | PC do Paulo — Detonado Super Mario World (2024, PT-BR) | **Ingestão primária** (texto completo, secret exits e Star World) | <https://www.pcdopaulo.com/2024/09/detonado-super-nintendo-super-mario.html> |
> | Super Mario Wiki — *Secret exit* | **Validação canônica do gating** (as 24 saídas secretas) | <https://www.mariowiki.com/Secret_exit> |
> | Super Mario Wiki — *Super Mario World* | Validação por nível/área | <https://www.mariowiki.com/Super_Mario_World> |
> | YouTube — Todas as Saídas Secretas | Referência visual das rotas | <https://www.youtube.com/watch?v=KjhSUdv5Lwo> |

Estrutura real simplificada para a demo (~5 áreas principais + camada secreta). As evidências exatas de cada página vêm do detonado na autoria da wiki.

| Área | Conteúdo | Papel no gating |
|---|---|---|
| **Yoshi's Island** (hub) | Fases 1–4, Yoshi's House, **Iggy's Castle** | Tutorial; boss libera Donut Plains |
| **Donut Plains** | Fases 1–4, **Green Switch Palace**, Donut Secret 1 (keyhole → **Star Road**), **Ludwig's Castle** | Switch Palace desbloqueia blocos "!" nos mundos seguintes; boss libera Forest of Illusion |
| **Forest of Illusion** | Fases com **múltiplas saídas** (labirinto: sem a saída secreta certa, repete-se a área), **Blue Switch Palace**, **Roy's Castle** | O **momento da demo**: casual entra em loop na floresta |
| **Chocolate Island** | Fases, Chocolate Secret, **Wendy's Castle** | Boss libera o acesso ao Valley of Bowser |
| **Valley of Bowser** | Fases 1–4, **Larry's Castle** (final) | Fim do caminho principal |
| **Star Road → Special Zone** | Acesso só por **secret exits/keyholes**; 8 níveis especiais | Conteúdo do completionist; expansão do conhecimento |

Power-ups como "equipamento": **Cape Feather** (voo — ideal para castelos), **Fire Flower**, **Yoshi** — o ProgressionAdvisor sugere qual levar ao `boss_engaged`.

## 6. Sequências de demo (as 3 fitas)

| Fita | Roteiro de eventos | Saída esperada no console |
|---|---|---|
| **casual.ts** | Caminho principal, sem segredos, inventário consultado com frequência, pausas longas | Perfil `casual`; ao entrar na Forest of Illusion, **loop**: ProgressionAdvisor detecta o gating e aponta a saída secreta; a leitura rica da wiki complementa (keyhole + power-up) |
| **completionist.ts** | Secret exits, Switch Palaces, Dragon Coins, inventário constante, revisita áreas | Perfil `completionist`; dicas do que falta coletar por área; caminho para a Star Road |
| **speedrunner.ts** | Deltas curtos, direto aos castelos (Iggy → Ludwig → Roy → Wendy → Larry), zero desvios | Perfil `speedrunner`; ProgressionAdvisor dá o próximo objetivo; a leitura rica da wiki complementa a rota |

`npm run demo -- fita=casual` sobe o EMQX, espera o MQTTX confirmar a subscrição, publica a fita no broker e imprime as recomendações no console enquanto os eventos aparecem no MQTTX. A fita padrão é `casual`; `speed=<n>` acelera os delays. Para ver as duas origens na mesma fita, inicie o `world-advisor` antes da demo (instruções em [`agents/world-advisor/README.md`](./agents/world-advisor/README.md)): o observador `mqttx sub -t 'game/#'` mostra `progression-advisor` e `world-advisor` publicando em `game/recommendations`.

## 7. Testes

- **Unitários por componente** com o double síncrono do contrato (`tests/helpers/event-bus-double.ts`) e fitas mínimas: profiler (sinais → perfil), progression (gating → recomendação), loader (frontmatter → índice; campo faltante = erro de schema da wiki), console (formatação com origem/evidência).
- **`MqttEventBus`**: ClientProxy falso verifica tópico, envelope, QoS 1, entrega local isolada e drenagem com ack.
- **Contrato de eventos**: schema/tipo compartilhado — quebrar o payload quebra o build. A CI roda sem broker (`npm test` + `npm run typecheck` + `npm run check:wiki`).
- **`world-advisor`**: suíte Python (`uv run pytest`) com fakes de MCP, LLM e barramento — sem broker, chave de API ou servidor MCP; job separado na CI.
