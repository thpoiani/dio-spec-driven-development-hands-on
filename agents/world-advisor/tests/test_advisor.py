from fakes import FakeAdviceModel, FakeEventBus, FakeWikiRetriever, profile_changed

from world_advisor.advisor import WorldAdvisor
from world_advisor.models import GameEvent, RecommendationDraft

PAGE = "openwiki/super-mario-world/levels/forest-of-illusion-4.md"


def test_profile_changed_publishes_world_advice_with_retrieved_evidence() -> None:
    retriever = FakeWikiRetriever({PAGE: "# Forest of Illusion 4\nSaída secreta no topo."})
    model = FakeAdviceModel(
        RecommendationDraft(message="Use a Capa Feather para alcançar a saída.", wikiPage=PAGE)
    )
    bus = FakeEventBus()

    WorldAdvisor(retriever, model, bus).advise(profile_changed())

    assert len(bus.published) == 1
    published = bus.published[0]
    assert published.type == "game/recommendations"
    assert published.sessionId == "sessao-1"
    assert published.ts == 123
    assert published.data["source"] == "world-advisor"
    assert published.data["profile"] == "completionist"
    assert published.data["message"] == "Use a Capa Feather para alcançar a saída."
    assert published.data["evidence"]["wikiPage"] == PAGE


def test_invented_wiki_page_is_not_published() -> None:
    retriever = FakeWikiRetriever({PAGE: "# Forest of Illusion 4\nSaída secreta no topo."})
    model = FakeAdviceModel(
        RecommendationDraft(
            message="Pule o chefe pela direita.",
            wikiPage="openwiki/super-mario-world/levels/invented.md",
        )
    )
    bus = FakeEventBus()

    WorldAdvisor(retriever, model, bus).advise(profile_changed())

    assert bus.published == []


def test_dedupe_by_session_and_profile() -> None:
    retriever = FakeWikiRetriever({PAGE: "# Forest of Illusion 4\nSaída secreta no topo."})
    model = FakeAdviceModel(
        RecommendationDraft(message="Use a Capa Feather para alcançar a saída.", wikiPage=PAGE)
    )
    bus = FakeEventBus()
    advisor = WorldAdvisor(retriever, model, bus)

    advisor.advise(profile_changed(profile="casual"))
    advisor.advise(profile_changed(profile="completionist", ts=124))
    advisor.advise(profile_changed(profile="casual", ts=125))

    assert [event.data["profile"] for event in bus.published] == ["casual", "completionist"]
    assert len(model.calls) == 2


def test_telemetry_event_does_not_trigger_the_agent() -> None:
    retriever = FakeWikiRetriever({PAGE: "# Forest of Illusion 4\nSaída secreta no topo."})
    model = FakeAdviceModel(
        RecommendationDraft(message="Use a Capa Feather para alcançar a saída.", wikiPage=PAGE)
    )
    bus = FakeEventBus()

    WorldAdvisor(retriever, model, bus).advise(
        GameEvent(
            type="game/telemetry/level_completed",
            sessionId="sessao-1",
            ts=123,
            data={"levelId": "forest-of-illusion-4", "durationMs": 42000},
        )
    )

    assert bus.published == []
    assert model.calls == []


def test_transient_retrieval_failure_is_retried() -> None:
    retriever = FakeWikiRetriever({PAGE: "# Forest of Illusion 4\nSaída secreta no topo."})
    retriever.fail_times = 1
    bus = FakeEventBus()

    WorldAdvisor(
        retriever,
        FakeAdviceModel(
            RecommendationDraft(message="Use a Capa Feather para alcançar a saída.", wikiPage=PAGE)
        ),
        bus,
    ).advise(profile_changed())

    assert len(bus.published) == 1


def test_permanent_retrieval_failure_does_not_publish() -> None:
    retriever = FakeWikiRetriever({PAGE: "# Forest of Illusion 4\nSaída secreta no topo."})
    retriever.fail_times = 99
    bus = FakeEventBus()

    WorldAdvisor(
        retriever,
        FakeAdviceModel(
            RecommendationDraft(message="Use a Capa Feather para alcançar a saída.", wikiPage=PAGE)
        ),
        bus,
    ).advise(profile_changed())

    assert bus.published == []


def test_model_failure_does_not_publish() -> None:
    retriever = FakeWikiRetriever({PAGE: "# Forest of Illusion 4\nSaída secreta no topo."})
    model = FakeAdviceModel(
        RecommendationDraft(message="Use a Capa Feather para alcançar a saída.", wikiPage=PAGE)
    )
    model.fail_times = 99
    bus = FakeEventBus()

    WorldAdvisor(retriever, model, bus).advise(profile_changed())

    assert bus.published == []
