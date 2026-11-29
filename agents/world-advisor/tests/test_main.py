from fakes import StubMqttClient, StubStructuredChat, StubToolCaller
from world_advisor.main import Settings, build
from world_advisor.models import RecommendationDraft

REPO_ROOT = "/repo"
PAGE = "openwiki/super-mario-world/world-map.md"


def test_build_wires_advisor_to_profile_changed() -> None:
    client = StubMqttClient()
    settings = Settings(world_advisor_root=REPO_ROOT, openrouter_api_key="chave-de-teste")

    _, _, _ = build(
        settings,
        client=client,
        tool_caller=StubToolCaller({}),
        chat=StubStructuredChat(RecommendationDraft(message="dica", wikiPage=PAGE)),
    )

    assert client.subscriptions == [("game/profile_changed", 1)]


def test_settings_loads_env_file_from_agent_directory(monkeypatch, tmp_path) -> None:
    env = tmp_path / ".env"
    env.write_text("WORLD_ADVISOR_MAX_PAGES=7\n", encoding="utf-8")
    monkeypatch.setitem(Settings.model_config, "env_file", env)

    assert Settings().world_advisor_max_pages == 7
