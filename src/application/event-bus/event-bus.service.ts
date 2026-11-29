import { type GameEvent, type GameTopic } from "../../domain/events/game-events.js";

/**
 * A seam do sistema — o contrato de eventos, independente do transporte.
 *
 * `publish` e `subscribe` falam a mesma string de tópico (`event.type`).
 * `drain` permite ao produtor esperar que o transporte esvazie as mensagens
 * pendentes antes de encerrar o processo. A única implementação de runtime
 * é `MqttEventBus`; os testes usam um double em `tests/helpers/`.
 */
export abstract class EventBusService {
  abstract publish<T extends GameTopic>(event: GameEvent<T>): void;
  abstract publish(event: GameEvent): void;

  abstract subscribe<T extends GameTopic>(
    topic: T,
    handler: (event: GameEvent<T>) => void,
  ): void;
  abstract subscribe(topic: string, handler: (event: GameEvent) => void): void;

  abstract drain(): Promise<void>;
}
