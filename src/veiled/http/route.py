from __future__ import annotations

from urllib.parse import quote


class Route:
    """A Veiled API route. Requests with one method and template share one rate limit."""

    def __init__(self, method: str, template: str, **parameters: int | str) -> None:
        self.method = method
        self.key = f"{method} {template}"
        self.path = template.format_map(
            {name: quote(str(value), safe="") for name, value in parameters.items()}
        )
        self.serial = method != "GET" and "/interactions/" not in template
