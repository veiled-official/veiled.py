from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .interactions import EphemeralMessage, Interaction
    from .message import Message, PartialMessage

__all__ = (
    "ClientException",
    "ConnectionClosed",
    "Forbidden",
    "GatewayNotFound",
    "HTTPException",
    "IncompleteUpload",
    "InteractionResponded",
    "InvalidData",
    "LoginFailure",
    "NotFound",
    "PrivilegedIntentsRequired",
    "RateLimited",
    "RequestFailed",
    "RequestTimeout",
    "UnsupportedFeature",
    "VeiledException",
    "VeiledServerError",
)


class VeiledException(Exception):
    """Base class of every exception that veiled.py raises."""


class ClientException(VeiledException):
    """An operation on the client failed, usually because the client was used incorrectly."""


class UnsupportedFeature(ClientException):
    """Veiled or this version of veiled.py does not support the requested feature."""


class InvalidData(ClientException):
    """Veiled sent data that the library cannot read."""


class IncompleteUpload(ClientException):
    """Veiled published a message without some of its files. Do not send the message again.

    ``message`` is the published message and ``failures`` holds the error texts.
    """

    def __init__(self, message: Message | PartialMessage | EphemeralMessage, failures: list[str]) -> None:
        self.message = message
        self.failures = failures
        super().__init__(f"Veiled published the message without {len(failures)} files: {'; '.join(failures)}")


class InteractionResponded(ClientException):
    """The bot already answered the interaction. Use ``interaction.followup`` or
    :meth:`Interaction.edit_original_response`.
    """

    def __init__(self, interaction: Interaction[Any]) -> None:
        self.interaction = interaction
        super().__init__("This interaction already has an answer. Use interaction.followup to send more.")


class LoginFailure(ClientException):
    """The bot token is malformed or Veiled rejected it."""


class PrivilegedIntentsRequired(ClientException):
    """The bot requested a privileged intent that is not approved for its application.

    The privileged intents are ``members``, ``message_content`` and ``presences``.
    """

    def __init__(self, shard_id: int) -> None:
        self.shard_id = shard_id
        super().__init__(
            f"Shard {shard_id} requested a privileged intent that is not approved. "
            "Request members, message_content or presences for your application in the Veiled "
            "developer portal, or disable these intents."
        )


class ConnectionClosed(ClientException):
    """The gateway refused or closed the connection.

    ``reason`` holds the text from the gateway.
    """

    def __init__(self, reason: str, *, shard_id: int) -> None:
        self.reason = reason
        self.shard_id = shard_id
        super().__init__(f"The gateway connection of shard {shard_id} closed: {reason}")


class GatewayNotFound(VeiledException):
    """The API returned no usable gateway address."""


class RateLimited(VeiledException):
    """Veiled asked for a longer wait than ``max_ratelimit_timeout`` allows.

    ``retry_after`` is the wait in seconds.
    """

    def __init__(self, retry_after: float) -> None:
        self.retry_after = retry_after
        super().__init__(f"Veiled asks for a wait of {retry_after:.2f} seconds before the next request.")


class RequestFailed(VeiledException):
    """No complete response arrived. Veiled may have processed the request."""


class RequestTimeout(RequestFailed, TimeoutError):
    """The request timed out. Veiled may have processed it, so the library did not send it again."""


class HTTPException(VeiledException):
    """Veiled answered a request with an error.

    ``status`` is the HTTP status, ``code`` is the Veiled error code or ``None``, ``text`` is the error
    text and ``retry_after`` is the value of the ``Retry-After`` header in seconds or ``None``.
    """

    def __init__(
        self, status: int, text: str, *, code: str | None = None, retry_after: float | None = None
    ) -> None:
        self.status = status
        self.text = text
        self.code = code
        self.retry_after = retry_after
        detail = f" (error code: {code})" if code else ""
        super().__init__(f"{status}{detail}: {text}")


class Forbidden(HTTPException):
    """The status code is 403."""


class NotFound(HTTPException):
    """The status code is 404."""


class VeiledServerError(HTTPException):
    """The status code is 500 or higher."""
