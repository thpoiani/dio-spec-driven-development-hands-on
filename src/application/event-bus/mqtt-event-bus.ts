import { Inject, Injectable } from "@nestjs/common";
import {
  type ClientProxy,
  MqttRecordBuilder,
} from "@nestjs/microservices";
import { lastValueFrom } from "rxjs";
import {
  type GameEvent,
  type GameTopic,
} from "../../domain/events/game-events.js";
import { EventBusService } from "./event-bus.service.js";

/** Token de injeção do client MQTT do Nest. */
export const GAME_EVENTS_CLIENT = Symbol("GAME_EVENTS_CLIENT");

const DRAIN_TIMEOUT_MS = 2_000;
const DRAIN_QUIET_MS = 25;

/**
 * EventBus sobre o transporter MQTT do NestJS (`@nestjs/microservices`).
 *
 * `publish` usa `ClientProxy.emit` com QoS 1 no tópico `event.type`; as
 * mensagens que voltam do broker são entregues por `deliver`, chamado pela
 * ponte `@EventPattern`. Assim os consumidores continuam falando apenas
 * com o contrato `EventBusService`.
 */
@Injectable()
export class MqttEventBus extends EventBusService {
  private readonly handlers = new Map<string, Array<(event: GameEvent) => void>>();
  private readonly pendentes = new Set<Promise<void>>();
  private entregas = 0;

  constructor(
    @Inject(GAME_EVENTS_CLIENT) private readonly client: ClientProxy,
  ) {
    super();
  }

  publish<T extends GameTopic>(event: GameEvent<T>): void;
  publish(event: GameEvent): void;
  publish(event: GameEvent): void {
    const record = new MqttRecordBuilder(event).setQoS(1).build();
    const ack = lastValueFrom(
      this.client.emit<unknown, unknown>(event.type, record),
      { defaultValue: undefined },
    )
      .then(() => undefined)
      .catch((error: unknown) => {
        console.error(
          `[mqtt-event-bus] falha ao publicar no tópico "${event.type}":`,
          error,
        );
      });
    this.pendentes.add(ack);
    void ack.finally(() => this.pendentes.delete(ack));
  }

  subscribe<T extends GameTopic>(
    topic: T,
    handler: (event: GameEvent<T>) => void,
  ): void;
  subscribe(topic: string, handler: (event: GameEvent) => void): void;
  subscribe(topic: string, handler: (event: GameEvent) => void): void {
    const handlers = this.handlers.get(topic) ?? [];
    handlers.push(handler);
    this.handlers.set(topic, handlers);
  }

  /** Entrega local de uma mensagem recebida do broker (usada pela ponte). */
  deliver(event: GameEvent): void {
    this.entregas += 1;
    for (const handler of this.handlers.get(event.type) ?? []) {
      try {
        handler(event);
      } catch (error) {
        console.error(
          `[mqtt-event-bus] handler falhou no tópico "${event.type}":`,
          error,
        );
      }
    }
  }

  /**
   * Espera os acks de publicação e um curto período de silêncio nas entregas,
   * com timeout, para a demo não fechar antes das recomendações chegarem.
   */
  async drain(): Promise<void> {
    const limite = Date.now() + DRAIN_TIMEOUT_MS;
    while (Date.now() < limite) {
      while (this.pendentes.size > 0) {
        await Promise.all([...this.pendentes]);
      }
      const entregas = this.entregas;
      await new Promise((resolve) => setTimeout(resolve, DRAIN_QUIET_MS));
      if (this.pendentes.size === 0 && this.entregas === entregas) {
        return;
      }
    }
  }
}
