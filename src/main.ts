import "reflect-metadata";
import { NestFactory } from "@nestjs/core";
import { AppModule } from "./app.module.js";
import { MQTT_SERVER_OPTIONS } from "./infrastructure/mqtt/mqtt-config.js";

async function bootstrap(): Promise<void> {
  // A app é console: microserviço MQTT puro, sem adapter HTTP.
  const app = await NestFactory.createMicroservice(
    AppModule,
    MQTT_SERVER_OPTIONS,
  );
  await app.listen();
  // O broker é pré-requisito do runtime: npm run broker:up antes de npm start.
}

void bootstrap();
