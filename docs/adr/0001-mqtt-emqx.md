# ADR-0001 — Transporte de eventos via MQTT (EMQX)

- **Status**: aceito (etapa 07, `v0.7`)
- **Data**: nov/2026
- **Decisão do**: Thiago (registrada em sessão de grilling da etapa 07)

## Contexto

A etapa 05 entregou a demo com `EventBusService` sobre `@nestjs/event-emitter` (in-memory, síncrono). A tese do projeto começa nos eventos publicados num broker; sem transporte real, a seam nunca é exercitada e não há ponto de encaixe para um consumidor externo. A gravação ao vivo da etapa 07 precisa mostrar o barramento de fato acontecendo.

## Decisão

1. O transporter é **MQTT via `@nestjs/microservices`** (`ClientsModule.register` + `@EventPattern`). Não usamos `mqtt.js` cru na aplicação.
2. `EventBusService` passa a ser **classe abstrata** (`publish` / `subscribe` / `drain`); `MqttEventBus` é a única implementação de runtime. `EventBusModule` resolve o contrato via `useClass`, e os consumidores continuam injetando o mesmo token.
3. `publish` usa `ClientProxy.emit` com `MqttRecordBuilder.setQoS(1)` no tópico igual a `event.type`. A ponte `@EventPattern("game/#", { qos: 1 })` entrega as mensagens recebidas aos assinantes locais.
4. `drain()` espera os acks e um curto período de silêncio (com timeout de 2s) antes de fechar o processo.
5. O broker é **EMQX 5 stock** em `compose.yaml`, com apenas a porta 1883 publicada e **sem credenciais** (imagem sem autenticadores configurados). Dashboard 18083 não é exposto.
6. `npm run demo` sobe o broker (`podman compose up -d`), espera a porta, abre `mqttx sub -t 'game/#'` (devDependency `mqttx-cli`) **aguarda a confirmação de subscrição** e só então publica a fita.
7. `@nestjs/event-emitter` é removido do runtime; os testes usam um double síncrono em `tests/helpers/`. A CI roda sem broker.

## Alternativas consideradas

| Alternativa | Por que não |
|---|---|
| Manter o in-memory e publicar espelhado no MQTT | Duas fontes de verdade; a migração não exercitaria a seam |
| `mqtt.js` direto nos serviços | Perde o contrato do Nest (`ClientProxy`, `@EventPattern`) e espalha config de transporte |
| Kafka / RabbitMQ | Fora de escopo; mais pesado para a demo ao vivo |
| EMQX com usuário/senha | A demo local não precisa; credencial em compose viraria ruído didático |
| MQTTX como broker | MQTTX é cliente CLI, não broker |

## Consequências

- **Positivas**: o diff da etapa mostra o contrato sobrevivendo e só o transporte trocando; os eventos ficam visíveis em tempo real no MQTTX; consumidores determinísticos intactos.
- **Negativas**: `npm start` e `npm run demo` passam a exigir Podman com `podman compose` e a porta 1883 livre; a demo espera alguns segundos pelo CLI do MQTTX antes de publicar.
- **Não cobertas**: persistência/replay, TLS, autenticação, dashboard, tracing ponta a ponta, agente LLM — permanecem fora de escopo.
