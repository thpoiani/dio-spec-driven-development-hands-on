import { type ClientProxy, MqttRecord } from "@nestjs/microservices";
import { describe, expect, it } from "vitest";
import { Observable, of, Subject } from "rxjs";
import { MqttEventBus } from "../src/application/event-bus/mqtt-event-bus.js";
import {
  GAME_TOPIC,
  type GameEvent,
} from "../src/domain/events/game-events.js";

function envelope(
  type: GameEvent["type"],
  ts: number,
): GameEvent {
  return {
    type,
    sessionId: "sessao-mqtt",
    ts,
    data: {},
  } as GameEvent;
}

class ClientProxyStub {
  readonly emitidas: Array<{ topic: string; record: MqttRecord }> = [];
  readonly ack = new Subject<void>();

  constructor(private readonly automatico = true) {}

  emit(topic: string, record: MqttRecord): Observable<unknown> {
    this.emitidas.push({ topic, record });
    return this.automatico ? of(undefined) : this.ack.asObservable();
  }
}

function makeBus(stub: ClientProxyStub): MqttEventBus {
  return new MqttEventBus(stub as unknown as ClientProxy);
}

describe("MqttEventBus (transporte MQTT via @nestjs/microservices)", () => {
  it("publica no tópico do evento com envelope completo e QoS 1", () => {
    const stub = new ClientProxyStub();
    const bus = makeBus(stub);
    const evento = envelope(GAME_TOPIC.areaEntered, 10);

    bus.publish(evento);

    expect(stub.emitidas).toHaveLength(1);
    expect(stub.emitidas[0]?.topic).toBe(GAME_TOPIC.areaEntered);
    expect(stub.emitidas[0]?.record.data).toEqual(evento);
    expect(stub.emitidas[0]?.record.options?.qos).toBe(1);
  });

  it("entrega mensagens recebidas do broker só aos assinantes do tópico", () => {
    const bus = makeBus(new ClientProxyStub());
    const area: GameEvent[] = [];
    const recomendações: GameEvent[] = [];
    bus.subscribe(GAME_TOPIC.areaEntered, (e) => area.push(e));
    bus.subscribe(GAME_TOPIC.recommendations, (e) => recomendações.push(e));

    bus.deliver(envelope(GAME_TOPIC.areaEntered, 1));

    expect(area).toHaveLength(1);
    expect(recomendações).toHaveLength(0);
  });

  it("isola a falha de um handler na entrega vinda do broker", () => {
    const bus = makeBus(new ClientProxyStub());
    const recebidos: GameEvent[] = [];
    bus.subscribe(GAME_TOPIC.areaEntered, () => {
      throw new Error("handler quebrado");
    });
    bus.subscribe(GAME_TOPIC.areaEntered, (e) => recebidos.push(e));

    expect(() => bus.deliver(envelope(GAME_TOPIC.areaEntered, 1))).not.toThrow();
    expect(recebidos).toHaveLength(1);
  });

  it("drain aguarda o ack das publicações pendentes", async () => {
    const stub = new ClientProxyStub(false);
    const bus = makeBus(stub);

    bus.publish(envelope(GAME_TOPIC.levelStarted, 1));
    const drenado = bus.drain();
    let resolveu = false;
    void drenado.then(() => {
      resolveu = true;
    });

    await Promise.resolve();
    expect(resolveu).toBe(false);

    stub.ack.complete();
    await drenado;
    expect(resolveu).toBe(true);
  });
});
