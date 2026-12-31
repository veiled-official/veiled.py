from __future__ import annotations

from collections.abc import Generator
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ...interactions import Interaction


class Deferral:
    """Takes the place of the typing indicator for a slash command."""

    def __init__(self, interaction: Interaction[Any], *, ephemeral: bool) -> None:
        self._interaction = interaction
        self._ephemeral = ephemeral

    def __await__(self) -> Generator[Any, None, None]:
        return self._defer().__await__()

    async def __aenter__(self) -> None:
        await self._defer()

    async def __aexit__(self, *details: object) -> None:
        return None

    async def _defer(self) -> None:
        if not self._interaction.response.is_done():
            await self._interaction.response.defer(ephemeral=self._ephemeral)
