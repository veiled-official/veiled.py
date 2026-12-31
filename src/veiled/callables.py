from __future__ import annotations

import inspect
import sys
from collections.abc import Callable, Coroutine
from types import SimpleNamespace
from typing import Any, TypeAlias, get_type_hints

from .errors import ClientException

if sys.version_info >= (3, 14):
    from annotationlib import Format

Callback: TypeAlias = Callable[..., Coroutine[Any, Any, Any]]


def is_method(function: Callable[..., Any]) -> bool:
    """Return whether a function was defined in a class and still needs ``self``."""
    if inspect.ismethod(function):
        return False
    owner = getattr(inspect.unwrap(function), "__qualname__", "").rpartition(".")[0]
    return bool(owner) and not owner.endswith("<locals>")


def require_coroutine(function: Any, role: str) -> None:
    if not inspect.iscoroutinefunction(function):
        raise TypeError(f"The {role} must be a coroutine function.")


async def maybe_await(value: Any) -> Any:
    return await value if inspect.isawaitable(value) else value


async def call_bound(function: Callback, owner: Any, *args: Any) -> Any:
    """Call a function. A function from a class body receives ``owner`` as ``self``."""
    if owner is not None and is_method(function):
        return await function(owner, *args)
    return await function(*args)


def read_signature(callback: Callable[..., Any], *, skip: int, first: str) -> list[inspect.Parameter]:
    """Return the parameters after ``self`` and ``first`` with their annotations evaluated."""
    function = inspect.unwrap(callback)
    found = list(_signature(callback).parameters.values())
    if len(found) < skip:
        name = getattr(callback, "__name__", callback)
        raise ClientException(f"The callback of {name!r} needs a {first} parameter.")
    return [_resolve(item, function) for item in found[skip:]]


def members_of(cls: type) -> dict[str, Any]:
    """Return the attributes of a class and its bases in the order of their definition."""
    return {name: getattr(cls, name) for base in reversed(cls.__mro__) for name in vars(base)}


def _signature(callback: Callable[..., Any]) -> inspect.Signature:
    if sys.version_info >= (3, 14):
        return inspect.signature(callback, annotation_format=Format.FORWARDREF)
    return inspect.signature(callback)


def _resolve(source: inspect.Parameter, function: Any) -> inspect.Parameter:
    if source.annotation is source.empty:
        return source
    holder = SimpleNamespace(__annotations__={source.name: source.annotation})
    namespace = getattr(function, "__globals__", {})
    hints = get_type_hints(holder, globalns=namespace, include_extras=True)
    return source.replace(annotation=hints[source.name])
