"""Entrypoint do pacote: `uv run --project agents/world-advisor agents/world-advisor`."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from world_advisor.main import main  # noqa: E402

if __name__ == "__main__":
    main()
