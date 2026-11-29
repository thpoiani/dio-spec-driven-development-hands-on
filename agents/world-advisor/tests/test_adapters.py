import json

from fakes import StubMqttClient, StubStructuredChat, StubToolCaller
from world_advisor.adapters import McpWikiRetriever, MqttEventBus, OpenRouterAdviceModel
from world_advisor.models import GameEvent, RecommendationDraft

REPO_ROOT = "/repo"
PAGE = "openwiki/super-mario-world/world-map.md"


def test_mcp_retriever_search_returns_pages_from_refs() -> None:
    caller = StubToolCaller(
        {
            "openwiki_search": {
                "results": [
                    {"ref": [f"{PAGE}#áreas-e-gating"]},
                    {"ref": ["openwiki/super-mario-world/levels/valley-of-bowser-4.md#saídas"]},
                ]
            }
        }
    )

    pages = McpWikiRetriever(REPO_ROOT, tool_caller=caller).search("perfil completionist")

    assert pages == [PAGE, "openwiki/super-mario-world/levels/valley-of-bowser-4.md"]
    assert caller.calls[0][0] == "openwiki_search"
    assert caller.calls[0][1]["root"] == REPO_ROOT
    assert caller.calls[0][1]["query"] == "perfil completionist"


def test_mcp_retriever_deduplicates_pages_from_multiple_sections() -> None:
    caller = StubToolCaller(
        {
            "openwiki_search": {
                "results": [
                    {"ref": [f"{PAGE}#áreas-e-gating"]},
                    {"ref": [f"{PAGE}#fontes"]},
                ]
            }
        }
    )

    assert McpWikiRetriever(REPO_ROOT, tool_caller=caller).search("completionist") == [PAGE]


def test_mcp_retriever_read_uses_sections_from_search() -> None:
    caller = StubToolCaller(
        {
            "openwiki_search": {"results": [{"ref": [f"{PAGE}#áreas-e-gating"]}]},
            "openwiki_read": {
                "page": PAGE,
                "sections": [{"section": "áreas-e-gating", "content": "## Áreas e gating\n24 saídas secretas."}],
            },
        }
    )
    retriever = McpWikiRetriever(REPO_ROOT, tool_caller=caller)
    retriever.search("perfil completionist")

    text = retriever.read(PAGE)

    assert text == "## Áreas e gating\n24 saídas secretas."
    assert caller.calls[1] == (
        "openwiki_read",
        {"root": REPO_ROOT, "page": PAGE, "sections": ["áreas-e-gating"]},
    )


def test_openrouter_model_generates_ptbr_advice_from_pages() -> None:
    draft = RecommendationDraft(message="Use a Capa Feather.", wikiPage=PAGE)
    chat = StubStructuredChat(draft)

    result = OpenRouterAdviceModel(chat=chat).generate(
        "completionist", {PAGE: "## Saídas\n24 secretas."}
    )

    prompt = chat.messages[0][0].content
    assert "português do Brasil" in prompt
    assert "completionist" in prompt
    assert PAGE in prompt
    assert result is draft


def test_mqtt_bus_delivers_nest_envelope_to_subscriber() -> None:
    client = StubMqttClient()
    received: list[GameEvent] = []
    bus = MqttEventBus(client)
    bus.subscribe("game/profile_changed", received.append)

    client.emit_message(
        "game/profile_changed",
        {
            "pattern": "game/profile_changed",
            "data": {
                "type": "game/profile_changed",
                "sessionId": "s1",
                "ts": 123,
                "data": {"profile": "casual"},
            },
        },
    )

    assert received[0].sessionId == "s1"
    assert received[0].data["profile"] == "casual"


def test_mqtt_bus_publishes_recommendation_with_qos1() -> None:
    client = StubMqttClient()

    MqttEventBus(client).publish(
        GameEvent(
            type="game/recommendations",
            sessionId="s1",
            ts=123,
            data={"source": "world-advisor", "profile": "casual", "message": "dica", "evidence": {"wikiPage": PAGE}},
        )
    )

    topic, payload, qos = client.published[0]
    assert topic == "game/recommendations"
    assert qos == 1
    wire = json.loads(payload)
    assert wire["pattern"] == "game/recommendations"
    assert wire["data"]["type"] == "game/recommendations"
    assert wire["data"]["data"]["source"] == "world-advisor"
    assert wire["data"]["data"]["evidence"]["wikiPage"] == PAGE


def test_mqtt_bus_subscribes_to_profile_changed_and_delivers() -> None:
    client = StubMqttClient()
    received: list[GameEvent] = []
    bus = MqttEventBus(client)
    bus.subscribe("game/profile_changed", received.append)

    assert client.subscriptions == [("game/profile_changed", 1)]

    client.emit_message(
        "game/profile_changed",
        {"type": "game/profile_changed", "sessionId": "s1", "ts": 123, "data": {"profile": "casual"}},
    )

    assert received[0].sessionId == "s1"
    assert received[0].data["profile"] == "casual"


def test_mqtt_bus_renews_subscriptions_on_connect() -> None:
    client = StubMqttClient()
    bus = MqttEventBus(client)
    bus.subscribe("game/profile_changed", lambda event: None)

    client.emit_connect()

    assert client.subscribe_after_connect == [("game/profile_changed", 1)]


def test_mqtt_bus_drain_waits_for_pending_publishes() -> None:
    client = StubMqttClient()
    bus = MqttEventBus(client)
    bus.publish(
        GameEvent(
            type="game/recommendations",
            sessionId="s1",
            ts=123,
            data={"source": "world-advisor", "profile": "casual", "message": "dica", "evidence": {"wikiPage": PAGE}},
        )
    )

    bus.drain()

    assert [ack.waited for ack in client.acked] == [1]
