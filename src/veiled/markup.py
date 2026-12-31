from __future__ import annotations

import re
from html import unescape

_MENTION_SPAN = re.compile(
    r'<span\b(?=[^>]*\bdata-type="(?P<type>user|role|everyone|here|time)")'
    r'(?:(?=[^>]*\bdata-id="(?P<id>\d+)"))?[^>]*>(?P<text>.*?)</span>',
    re.DOTALL,
)
_PREFIXES = {"user": "@", "role": "@&"}


def restore_mentions(content: str) -> str:
    """Turn the HTML that Veiled stores for a mention back into the text that a bot sends."""
    return _MENTION_SPAN.sub(_restore, content)


def _restore(match: re.Match[str]) -> str:
    prefix = _PREFIXES.get(match["type"])
    return f"<{prefix}{match['id']}>" if prefix and match["id"] else unescape(match["text"])
