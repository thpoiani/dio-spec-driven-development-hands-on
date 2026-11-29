import { Controller, Inject } from "@nestjs/common";
import { EventPattern, Payload } from "@nestjs/microservices";
import { type GameEvent } from "../../domain/events/game-events.js";
import { MqttEventBus } from "./mqtt-event-bus.js";

/**
 * Única ponte entre o transporter MQTT do Nest e os assinantes do contrato.
 * O filtro `game/#` cobre telemetria, perfil e recomendações; nenhum
 * consumidor sabe que a mensagem veio do broker.
 */
@Controller()
export class MqttEventBridge {
  constructor(@Inject(MqttEventBus) private readonly bus: MqttEventBus) {}

  @EventPattern("game/#", { qos: 1 })
  onGameEvent(@Payload() event: GameEvent): void {
    if (event && typeof event === "object" && typeof event.type === "string") {
      this.bus.deliver(event);
    }
  }
}
