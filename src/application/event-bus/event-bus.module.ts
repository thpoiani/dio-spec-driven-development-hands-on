import { Module } from "@nestjs/common";
import { ClientsModule, Transport } from "@nestjs/microservices";
import { MQTT_URL } from "../../infrastructure/mqtt/mqtt-config.js";
import { EventBusService } from "./event-bus.service.js";
import { MqttEventBridge } from "./mqtt-event-bridge.js";
import { GAME_EVENTS_CLIENT, MqttEventBus } from "./mqtt-event-bus.js";

/**
 * O módulo de eventos: a seam `EventBusService` é resolvida para o
 * transporte MQTT. A ponte `@EventPattern` devolve as mensagens do broker
 * aos assinantes do contrato — nenhum consumidor muda.
 */
@Module({
  imports: [
    ClientsModule.register([
      {
        name: GAME_EVENTS_CLIENT,
        transport: Transport.MQTT,
        options: { url: MQTT_URL },
      },
    ]),
  ],
  controllers: [MqttEventBridge],
  providers: [
    { provide: EventBusService, useClass: MqttEventBus },
    { provide: MqttEventBus, useExisting: EventBusService },
  ],
  exports: [EventBusService],
})
export class EventBusModule {}
