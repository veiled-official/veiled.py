from __future__ import annotations

import json
import math

from ..errors import Forbidden, HTTPException, NotFound, VeiledServerError

_ERRORS: dict[int, type[HTTPException]] = {403: Forbidden, 404: NotFound}


def parse_body(raw: bytes) -> object:
    text = raw.decode("utf-8", "replace")
    try:
        return json.loads(text)
    except ValueError:
        return text or None


def to_error(status: int, reason: str | None, body: object, retry_after: str | None) -> HTTPException:
    fields = body if isinstance(body, dict) else {}
    text = next((value for key in ("error", "message") if isinstance(value := fields.get(key), str)), None)
    code = fields.get("code")
    error_class = VeiledServerError if status >= 500 else _ERRORS.get(status, HTTPException)
    return error_class(
        status,
        text or reason or "The request failed.",
        code=code if isinstance(code, str) else None,
        retry_after=_parse_seconds(retry_after),
    )


def _parse_seconds(value: str | None) -> float | None:
    try:
        seconds = float(value or "")
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None
