from __future__ import annotations

import importlib.util
import inspect
import sys
from collections.abc import Mapping
from importlib.machinery import ModuleSpec
from types import MappingProxyType, ModuleType
from typing import TYPE_CHECKING, Any

from ...callables import maybe_await
from .errors import (
    ExtensionAlreadyLoaded,
    ExtensionFailed,
    ExtensionNotFound,
    ExtensionNotLoaded,
    NoEntryPointError,
)

if TYPE_CHECKING:
    from .bot import Bot


class ExtensionLoader:
    """Loads and unloads the modules that add commands and cogs to a bot."""

    def __init__(self, bot: Bot) -> None:
        self._bot = bot
        self._loaded: dict[str, ModuleType] = {}

    @property
    def loaded(self) -> Mapping[str, ModuleType]:
        return MappingProxyType(self._loaded)

    async def load(self, name: str, package: str | None) -> None:
        name = _resolve(name, package)
        if name in self._loaded:
            raise ExtensionAlreadyLoaded(name)
        await self._start(name, _find(name))

    async def unload(self, name: str, package: str | None) -> None:
        name = _resolve(name, package)
        await self._stop(name, self._get(name))

    async def reload(self, name: str, package: str | None) -> None:
        name = _resolve(name, package)
        old = self._get(name)
        spec = _find(name)
        saved = {key: module for key, module in sys.modules.items() if _belongs(key, name)}
        await self._stop(name, old)
        try:
            await self._start(name, spec)
        except Exception:
            sys.modules.update(saved)
            await old.setup(self._bot)
            self._loaded[name] = old
            raise

    def _get(self, name: str) -> ModuleType:
        module = self._loaded.get(name)
        if module is None:
            raise ExtensionNotLoaded(name)
        return module

    async def _start(self, name: str, spec: ModuleSpec) -> None:
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        try:
            if spec.loader is not None:
                spec.loader.exec_module(module)
            setup = getattr(module, "setup", None)
            if not inspect.iscoroutinefunction(setup):
                raise NoEntryPointError(name)
            await setup(self._bot)
        except NoEntryPointError:
            _forget(name)
            raise
        except Exception as error:
            await self._remove_traces(name)
            _forget(name)
            raise ExtensionFailed(name, error) from error
        self._loaded[name] = module

    async def _stop(self, name: str, module: ModuleType) -> None:
        await self._remove_traces(name)
        del self._loaded[name]
        try:
            teardown: Any = getattr(module, "teardown", None)
            if teardown is not None:
                await maybe_await(teardown(self._bot))
        except Exception as error:
            raise ExtensionFailed(name, error) from error
        finally:
            _forget(name)

    async def _remove_traces(self, name: str) -> None:
        for cog_name, cog in tuple(self._bot.cogs.items()):
            if _belongs(type(cog).__module__, name):
                await self._bot.remove_cog(cog_name)
        for command in tuple(self._bot.commands):
            if _belongs(command.callback.__module__, name):
                self._bot.remove_command(command.name)
        self._bot.tree._remove_module(lambda module: _belongs(module, name))
        self._bot._remove_listeners_of(lambda module: _belongs(module, name))


def _resolve(name: str, package: str | None) -> str:
    try:
        return importlib.util.resolve_name(name, package)
    except ImportError:
        raise ExtensionNotFound(name) from None


def _find(name: str) -> ModuleSpec:
    try:
        spec = importlib.util.find_spec(name)
    except ModuleNotFoundError:
        spec = None
    if spec is None:
        raise ExtensionNotFound(name)
    return spec


def _belongs(module: str | None, name: str) -> bool:
    return module is not None and (module == name or module.startswith(f"{name}."))


def _forget(name: str) -> None:
    for key in tuple(sys.modules):
        if _belongs(key, name):
            del sys.modules[key]
