from __future__ import annotations

__all__ = ("Paginator",)


class Paginator:
    """Splits lines into pages that fit in one message."""

    def __init__(
        self,
        prefix: str | None = "```",
        suffix: str | None = "```",
        max_size: int = 2000,
        linesep: str = "\n",
    ) -> None:
        self.prefix = prefix
        self.suffix = suffix
        self.max_size = max_size
        self.linesep = linesep
        self.clear()

    def clear(self) -> None:
        """Remove every page."""
        self._pages: list[str] = []
        self._lines: list[str] = []

    def add_line(self, line: str = "", *, empty: bool = False) -> None:
        """Add a line, and an empty line after it with ``empty``. A line that is too long raises."""
        limit = self.max_size - len(self._render([""]))
        if len(line) > limit:
            raise RuntimeError(f"Line exceeds maximum page size {limit}")
        if self._lines and len(self._render([*self._lines, line])) > self.max_size:
            self.close_page()
        self._lines.append(line)
        if empty and len(self._render([*self._lines, ""])) <= self.max_size:
            self._lines.append("")

    def close_page(self) -> None:
        """Finish the current page."""
        if self._lines:
            self._pages.append(self._render(self._lines))
        self._lines = []

    @property
    def pages(self) -> list[str]:
        """The pages, including the unfinished one."""
        return [*self._pages, self._render(self._lines)] if self._lines else list(self._pages)

    def __len__(self) -> int:
        return sum(len(page) for page in self.pages)

    def _render(self, lines: list[str]) -> str:
        parts = [self.prefix, *lines, self.suffix]
        return self.linesep.join(part for part in parts if part is not None)
