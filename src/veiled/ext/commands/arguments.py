from __future__ import annotations

from typing import TYPE_CHECKING, Any, get_args

from ...attachment import Attachment
from .converter import Greedy, is_optional, run_converters, unwrap_annotated
from .errors import (
    ArgumentParsingError,
    CommandError,
    MissingRequiredArgument,
    MissingRequiredAttachment,
    TooManyArguments,
)
from .flags import FlagConverter
from .parameters import Parameter

if TYPE_CHECKING:
    from .context import Context
    from .core import Command


class _NoMoreArguments(Exception):
    pass


class ArgumentParser:
    """Turns the text after a command name into the arguments of its callback."""

    def __init__(self, ctx: Context[Any], command: Command) -> None:
        self._ctx = ctx
        self._command = command
        self._view = ctx.view
        self._attachments = list(ctx.message.attachments)

    async def parse(self) -> None:
        """Fill ``ctx.args`` and ``ctx.kwargs``."""
        ctx = self._ctx
        ctx.args = [ctx] if self._command.cog is None else [self._command.cog, ctx]
        ctx.kwargs = {}
        for param in self._command.params.values():
            ctx.current_parameter = param
            if param.kind is param.KEYWORD_ONLY:
                ctx.kwargs[param.name] = await self._read_keyword(param)
                break
            if param.kind is param.VAR_POSITIONAL:
                await self._read_variable(param)
                break
            ctx.args.append(await self._read(param))
        ctx.current_parameter = None
        ctx.current_argument = None
        self._view.skip_ws()
        if not self._command.ignore_extra and not self._view.eof:
            raise TooManyArguments(f"Too many arguments passed to {self._command.qualified_name}")

    async def _read_keyword(self, param: Parameter) -> Any:
        if not self._command.rest_is_raw:
            return await self._read(param)
        self._ctx.current_argument = argument = self._view.read_rest()
        return await run_converters(self._ctx, param.converter, argument, param)

    async def _read_variable(self, param: Parameter) -> None:
        self._view.skip_ws()
        if self._view.eof and self._command.require_var_positional:
            raise MissingRequiredArgument(param)
        while not self._view.eof:
            try:
                self._ctx.args.append(await self._read(param))
            except _NoMoreArguments:
                break

    async def _read(self, param: Parameter) -> Any:
        converter = unwrap_annotated(param.converter)
        self._view.skip_ws()
        if isinstance(converter, Greedy):
            if converter.converter is Attachment:
                return self._take_attachments()
            if param.kind is param.VAR_POSITIONAL:
                return await self._read_greedy_variable(param, converter.converter)
            if param.kind is not param.KEYWORD_ONLY:
                return await self._read_greedy(param, converter.converter)
            converter = converter.converter
        if converter is Attachment or (is_optional(converter) and Attachment in get_args(converter)):
            return await self._read_attachment(param, converter)
        if self._view.eof:
            return await self._read_missing(param, converter)
        return await self._convert_next(param, converter)

    async def _convert_next(self, param: Parameter, converter: Any) -> Any:
        start = self._view.index
        if param.kind is param.KEYWORD_ONLY:
            argument = self._view.read_rest().strip()
        else:
            try:
                argument = self._view.get_quoted_word()
            except ArgumentParsingError:
                if not is_optional(converter):
                    raise
                self._view.index = start
                return None if param.required else await param.get_default(self._ctx)
        self._view.previous = start
        self._ctx.current_argument = argument
        return await run_converters(self._ctx, converter, argument, param)

    async def _read_missing(self, param: Parameter, converter: Any) -> Any:
        if param.kind is param.VAR_POSITIONAL:
            raise _NoMoreArguments
        if not param.required:
            return await param.get_default(self._ctx)
        if is_optional(converter):
            return None
        if isinstance(converter, type) and issubclass(converter, FlagConverter) and converter._can_be_empty():
            return await converter.convert(self._ctx, "")
        raise MissingRequiredArgument(param)

    async def _read_attachment(self, param: Parameter, converter: Any) -> Any:
        if self._attachments:
            return self._attachments.pop(0)
        if param.kind is param.VAR_POSITIONAL:
            raise _NoMoreArguments
        if not param.required:
            return await param.get_default(self._ctx)
        if is_optional(converter):
            return None
        raise MissingRequiredAttachment(param)

    def _take_attachments(self) -> list[Attachment]:
        taken, self._attachments = self._attachments, []
        return taken

    async def _read_greedy(self, param: Parameter, converter: Any) -> Any:
        found: list[Any] = []
        while not self._view.eof:
            start = self._view.index
            self._view.skip_ws()
            if self._view.eof:
                break
            try:
                self._ctx.current_argument = argument = self._view.get_quoted_word()
                found.append(await run_converters(self._ctx, converter, argument, param))
            except CommandError:
                self._view.index = start
                break
        return found if found or param.required else await param.get_default(self._ctx)

    async def _read_greedy_variable(self, param: Parameter, converter: Any) -> Any:
        start = self._view.index
        try:
            self._ctx.current_argument = argument = self._view.get_quoted_word()
            return await run_converters(self._ctx, converter, argument, param)
        except CommandError:
            self._view.index = start
            raise _NoMoreArguments from None
