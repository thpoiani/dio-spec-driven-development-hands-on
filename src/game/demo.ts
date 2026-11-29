import "reflect-metadata";
import { NestFactory } from "@nestjs/core";
import { MQTT_SERVER_OPTIONS } from "../infrastructure/mqtt/mqtt-config.js";
import { AppModule } from "../app.module.js";
import { EventBusService } from "../application/event-bus/event-bus.service.js";
import {
  startBroker,
  startMqttxObserver,
  stopMqttxObserver,
  waitForBroker,
} from "../infrastructure/mqtt/broker.js";
import { attachConsole } from "../presentation/console/console-ui.js";
import { readFileSync } from "node:fs";
import { type ChildProcess } from "node:child_process";
import { parseFita, runPlaythrough } from "./playthrough-runner.js";

const args = process.argv.slice(2);
const argValue = (key: string, fallback: string): string => {
  const found = args.find(
    (a) => a.startsWith(`--${key}=`) || a.startsWith(`${key}=`),
  );
  return found === undefined
    ? fallback
    : found.split("=").slice(1).join("=");
};

const fitaNome = argValue("fita", "casual");
const speed = Number(argValue("speed", "1"));

async function demo(): Promise<void> {
  startBroker();
  await waitForBroker();

  const app = await NestFactory.createMicroservice(AppModule, {
    ...MQTT_SERVER_OPTIONS,
    logger: false,
  });
  await app.listen();

  const bus = app.get(EventBusService);
  attachConsole(bus, (line) => console.log(line));

  const json = readFileSync(
    new URL(`./fitas/${fitaNome}.json`, import.meta.url),
    "utf8",
  );
  const fita = parseFita(json);

  console.log(`▶ Game Copilot — fita "${fitaNome}" (speed ${speed}x)\n`);
  const observer: ChildProcess = await startMqttxObserver();
  try {
    await runPlaythrough(fita, bus, { speed });
    await bus.drain();
  } finally {
    await stopMqttxObserver(observer);
    await app.close();
  }
}

void demo();
