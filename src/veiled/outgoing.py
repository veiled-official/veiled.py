from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from aiohttp import FormData

from .attachment import Attachment
from .embed import Embed
from .file import File
from .http import Route
from .mediatype import media_type
from .payload import Payload, read_object, read_str
from .utils import MISSING

if TYPE_CHECKING:
    from .http import HTTPClient
    from .ui.view import MessageView

MAX_FILES = 10


def one_or_many(name: str, one: Any, many: Any) -> list[Any]:
    """Combine a pair of options such as ``embed`` and ``embeds`` into one list."""
    if one is not None and many is not None:
        raise TypeError(f"Pass {name} or {name}s, not both.")
    if one is not None:
        return [one]
    return list(many or ())


def embed_body(embeds: Sequence[Embed]) -> list[dict[str, Any]]:
    if not all(isinstance(embed, Embed) for embed in embeds):
        raise TypeError("Each embed must be an Embed object.")
    return [embed.to_dict() for embed in embeds]


def view_body(view: MessageView | None) -> list[dict[str, Any]]:
    """Return the components of a view, or an empty list to remove them."""
    if view is None:
        return []
    if not getattr(view, "_is_message_view", False):
        raise TypeError(f"view must be a View or a LayoutView, not {type(view).__name__}.")
    return view.to_components()


async def message_body(
    http: HTTPClient,
    content: object,
    embeds: Sequence[Embed],
    files: Sequence[File],
    view: MessageView | None,
) -> Payload:
    """Build the part of a new message that lanes and interactions have in common."""
    body: Payload = {} if content is None else {"content": str(content)}
    if embeds:
        body["embeds"] = embed_body(embeds)
    if view is not None:
        body["components"] = view_body(view)
    if files:
        body["stagedUploadIds"] = await upload_files(http, files)
    return body


async def edit_body(
    http: HTTPClient,
    *,
    content: object,
    embed: Embed | None,
    embeds: Sequence[Embed],
    attachments: Sequence[Attachment | File],
    view: MessageView | None,
) -> Payload:
    """Build an edit. An option that is ``MISSING`` does not change."""
    if embed is not MISSING:
        if embeds is not MISSING:
            raise TypeError("Pass embed or embeds, not both.")
        embeds = [] if embed is None else [embed]
    body: Payload = {}
    if content is not MISSING:
        body["content"] = "" if content is None else str(content)
    if embeds is not MISSING:
        body["embeds"] = embed_body(embeds)
    if view is not MISSING:
        body["components"] = view_body(view)
    if attachments is not MISSING:
        body["attachmentIds"] = [str(item.id) for item in attachments if isinstance(item, Attachment)]
        files = [item for item in attachments if not isinstance(item, Attachment)]
        if files:
            body["stagedUploadIds"] = await upload_files(http, files)
    if not body:
        raise TypeError("Pass content, embed, embeds, attachments or view.")
    return body


async def upload_files(http: HTTPClient, files: Sequence[File]) -> list[str]:
    """Upload files before the message exists. Veiled accepts one upload at a time."""
    if len(files) > MAX_FILES:
        raise ValueError(f"A message can have at most {MAX_FILES} files.")
    if not all(isinstance(file, File) for file in files):
        raise TypeError("Each file must be a File object.")
    return [await _upload(http, file) for file in files]


async def _upload(http: HTTPClient, file: File) -> str:
    content = await file.read()

    def form() -> FormData:
        data = FormData()
        if file.description is not None:
            data.add_field("description", file.description)
        data.add_field("file", content, filename=file.filename, content_type=media_type(file.filename))
        return data

    return read_str(
        {"id": None, **_as_object(await http.request(Route("POST", "/uploads/staged"), form=form))}, "id"
    )


def read_sent(body: object) -> tuple[Payload, list[str]]:
    """Read the answer to a sent message: the message and the files that Veiled did not attach."""
    return read_object(body, "message"), read_failures(body)


def read_failures(body: object) -> list[str]:
    failures = _as_object(body).get("uploadFailures")
    return [str(item) for item in failures] if isinstance(failures, list) else []


def _as_object(body: object) -> Payload:
    return body if isinstance(body, dict) else {}
