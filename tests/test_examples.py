from __future__ import annotations

import re
import runpy
from pathlib import Path
from typing import Any

import pytest

import veiled

ROOT = Path(__file__).parent.parent
EXAMPLES = sorted((ROOT / "examples").glob("*.py"))
SAMPLES = re.findall(r"```python\n(.*?)```", (ROOT / "README.md").read_text(encoding="utf-8"), re.DOTALL)


@pytest.fixture(autouse=True)
def runs(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    tokens: list[str] = []

    def run(self: veiled.Client, token: str, **options: Any) -> None:
        tokens.append(token)

    monkeypatch.setattr(veiled.Client, "run", run)
    monkeypatch.setenv("VEILED_BOT_TOKEN", "token")
    return tokens


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
def test_the_examples_run(path: Path, runs: list[str]) -> None:
    runpy.run_path(str(path), run_name="__main__")
    assert runs == ["token"]


@pytest.mark.parametrize("source", SAMPLES)
def test_the_samples_of_the_readme_run(source: str, runs: list[str]) -> None:
    exec(compile(source, "README.md", "exec"), {"__name__": "__main__"})
    assert runs == ["token"]


def test_the_migration_guide_runs() -> None:
    guide = (ROOT / "guide/content/docs/migrating-from-discord-py.mdx").read_text(encoding="utf-8")
    after = re.findall(r'```python title="bot.py"\n(.*?)```', guide, re.DOTALL)[0]
    names: dict[str, Any] = {}
    exec(compile(after, "migrating-from-discord-py.mdx", "exec"), names)
    assert names["bot"].get_command("where") is not None
