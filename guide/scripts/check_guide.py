from __future__ import annotations

import ast
import re
import shutil
import subprocess
import sys
import textwrap
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock

import veiled
from veiled import app_commands, ui
from veiled.ext import commands, tasks

GUIDE = Path(__file__).resolve().parent.parent
DOCS = GUIDE / "content" / "docs"
OUTPUT = GUIDE / ".code-check"
IMPORTS = """import asyncio
import veiled
from veiled import app_commands, ui
from veiled.ext import commands, tasks
"""
VALUES = {
    "client": "veiled.Client",
    "bot": "commands.Bot",
    "tree": "app_commands.CommandTree[veiled.Client]",
    "intents": "veiled.Intents",
    "interaction": "veiled.Interaction[veiled.Client]",
    "room": "veiled.Room",
    "lane": "veiled.TextLane",
    "text_lane": "veiled.TextLane",
    "forum": "veiled.ForumLane",
    "category": "veiled.CategoryLane",
    "thread": "veiled.Thread",
    "member": "veiled.Member",
    "role": "veiled.Role",
    "message": "veiled.Message",
    "last_message": "veiled.Message",
    "embed": "veiled.Embed",
    "event": "veiled.ScheduledEvent",
    "test_room": "veiled.Object",
    "view": "ui.View",
    "webhook": "veiled.Webhook",
    "TicketForm": "type[ui.Modal]",
    "clean": "commands.Command",
    "remind": "tasks.Loop[Callable[..., Coroutine[Any, Any, None]]]",
    "build_report": "Callable[[], Awaitable[str]]",
    "text": "str",
    **{
        f"{name}_id": "int"
        for name in ("room", "lane", "user", "role", "message", "emoji", "webhook", "thread")
    },
}


def read_blocks(page: Path) -> Iterator[tuple[str, str]]:
    blocks = re.findall(
        r'```python(?: title="([^"]+)")?\n(.*?)```', page.read_text(encoding="utf-8"), re.DOTALL
    )
    for number, (title, code) in enumerate(blocks, 1):
        if title != "discord.py":
            yield title or f"block_{number}.py", code


def missing_names(code: str) -> list[str]:
    tree = ast.parse(code)
    used = {
        node.id for node in ast.walk(tree) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
    }
    return [name for name in VALUES if name in used and name not in defined_names(tree)]


def defined_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for statement in tree.body:
        if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.add(statement.name)
        elif not isinstance(statement, ast.Assign) or not reads_itself(statement):
            names |= {
                node.id
                for node in ast.walk(statement)
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
            }
    return names


def reads_itself(statement: ast.Assign) -> bool:
    stored = {
        node.id for target in statement.targets for node in ast.walk(target) if isinstance(node, ast.Name)
    }
    return any(isinstance(node, ast.Name) and node.id in stored for node in ast.walk(statement.value))


def write_block(page: Path, title: str, code: str) -> None:
    folder = OUTPUT / re.sub(r"\W", "_", str(page.relative_to(DOCS).with_suffix("")))
    file = folder / title
    file.parent.mkdir(parents=True, exist_ok=True)
    header = IMPORTS + "from collections.abc import Awaitable, Callable, Coroutine\nfrom typing import Any\n"
    header += "".join(f"{name}: {VALUES[name]}\n" for name in missing_names(code))
    if any(needs_a_connection(statement) for statement in ast.parse(code).body):
        code = "async def sample() -> None:\n" + textwrap.indent(code, "    ")
    file.write_text(header + code, encoding="utf-8")


def run_block(code: str) -> None:
    client = veiled.Client(intents=veiled.Intents.default())
    bot = commands.Bot("!", intents=veiled.Intents.all())
    known = {"client": client, "bot": bot, "tree": bot.tree, "intents": veiled.Intents.default()}
    names = {"__name__": "guide", "veiled": veiled, "app_commands": app_commands, "ui": ui}
    names |= {"commands": commands, "tasks": tasks}
    names |= {name: known.get(name) or MagicMock(name=name) for name in missing_names(code)}
    names |= {name: 1 for name in missing_names(code) if name.endswith("_id")}
    source = "\n".join(ast.unparse(node) for node in ast.parse(code).body if not needs_a_connection(node))
    exec(source, names)


def needs_a_connection(statement: ast.stmt) -> bool:
    if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return False
    return not isinstance(statement, ast.Import | ast.ImportFrom | ast.Assign) or any(
        isinstance(node, ast.Await | ast.AsyncFor | ast.comprehension) for node in ast.walk(statement)
    )


def broken_links(pages: list[Path]) -> list[str]:
    urls = {"/" + re.sub(r"(^|/)index$", "", str(page.relative_to(DOCS).with_suffix(""))) for page in pages}
    return [
        f"{page.relative_to(DOCS)}: {url}"
        for page in pages
        for url in re.findall(r"\]\((/[^)#]*)", page.read_text(encoding="utf-8"))
        if url not in urls
    ]


def main() -> int:
    shutil.rmtree(OUTPUT, ignore_errors=True)
    pages = sorted(DOCS.rglob("*.mdx"))
    problems = [f"Broken link in {link}" for link in broken_links(pages)]
    count = 0
    for page in pages:
        for title, code in read_blocks(page):
            count += 1
            write_block(page, title, code)
            try:
                run_block(code)
            except Exception as error:
                problems.append(f"{page.relative_to(DOCS)}, {title}: {error!r}")
    print("\n".join(problems))
    options = ["--config-file=", "--check-untyped-defs", "--disable-error-code=var-annotated"]
    options += ["--explicit-package-bases", "--namespace-packages", "--no-incremental"]
    types = subprocess.run([sys.executable, "-m", "mypy", *options, "."], check=False, cwd=OUTPUT)
    print(f"Checked {count} code blocks on {len(pages)} pages.")
    return 1 if problems else types.returncode


if __name__ == "__main__":
    sys.exit(main())
