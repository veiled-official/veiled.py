from __future__ import annotations

from .errors import ExpectedClosingQuoteError, InvalidEndOfQuotedStringError, UnexpectedQuoteError

QUOTES = {
    '"': '"',
    "‘": "’",
    "‚": "‛",
    "“": "”",
    "„": "‟",
    "⹂": "⹂",
    "「": "」",
    "『": "』",
    "〝": "〞",
    "﹁": "﹂",
    "﹃": "﹄",
    "＂": "＂",
    "｢": "｣",
    "«": "»",
    "‹": "›",
    "《": "》",
    "〈": "〉",
}
ALL_QUOTES = frozenset(QUOTES) | frozenset(QUOTES.values())


class StringView:
    """Reads a message word by word. ``index`` is the current position."""

    def __init__(self, text: str) -> None:
        self.buffer = text
        self.end = len(text)
        self.index = 0
        self.previous = 0

    @property
    def eof(self) -> bool:
        return self.index >= self.end

    def undo(self) -> None:
        self.index = self.previous

    def skip_ws(self) -> bool:
        start = self.index
        while not self.eof and self.buffer[self.index].isspace():
            self.index += 1
        return self.index > start

    def skip_string(self, text: str) -> bool:
        if not self.buffer.startswith(text, self.index):
            return False
        self.previous = self.index
        self.index += len(text)
        return True

    def read_rest(self) -> str:
        self.previous = self.index
        self.index = self.end
        return self.buffer[self.previous :]

    def get_word(self) -> str:
        self.previous = self.index
        while not self.eof and not self.buffer[self.index].isspace():
            self.index += 1
        return self.buffer[self.previous : self.index]

    def get_quoted_word(self) -> str:
        """Read one argument. Quotes group words, and a backslash escapes a quote."""
        self.previous = self.index
        closing = None if self.eof else QUOTES.get(self.buffer[self.index])
        if closing is not None:
            self.index += 1
        return self._read_plain() if closing is None else self._read_quoted(closing)

    def _read_plain(self) -> str:
        word: list[str] = []
        while not self.eof and not (char := self.buffer[self.index]).isspace():
            escaped = self._escaped(ALL_QUOTES)
            if escaped is None and char in ALL_QUOTES:
                raise UnexpectedQuoteError(char)
            word.append(self._take(escaped))
        return "".join(word)

    def _read_quoted(self, closing: str) -> str:
        word: list[str] = []
        marks = frozenset((self.buffer[self.index - 1], closing))
        while not self.eof:
            escaped = self._escaped(marks)
            if escaped is None and self.buffer[self.index] == closing:
                self.index += 1
                if not self.eof and not self.buffer[self.index].isspace():
                    raise InvalidEndOfQuotedStringError(self.buffer[self.index])
                return "".join(word)
            word.append(self._take(escaped))
        raise ExpectedClosingQuoteError(closing)

    def _escaped(self, marks: frozenset[str]) -> str | None:
        following = self.buffer[self.index + 1 : self.index + 2]
        return following if self.buffer[self.index] == "\\" and following in marks and following else None

    def _take(self, escaped: str | None) -> str:
        char = self.buffer[self.index] if escaped is None else escaped
        self.index += 1 if escaped is None else 2
        return char
