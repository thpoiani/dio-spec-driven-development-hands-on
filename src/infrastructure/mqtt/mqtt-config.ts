import { Transport } from "@nestjs/microservices";

/** URL do broker — a única configuração de transporte do projeto. */
export const MQTT_URL = process.env.MQTT_URL ?? "mqtt://127.0.0.1:1883";

/** Opções do microserviço MQTT (assinaturas com QoS 1). */
export const MQTT_SERVER_OPTIONS = {
  transport: Transport.MQTT,
  options: {
    url: MQTT_URL,
    subscribeOptions: { qos: 1 as const },
    gracefulShutdown: true,
    gracePeriod: 2_000,
  },
};
