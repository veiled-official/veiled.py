"""Zero-code discord.py compatibility and lightweight REST v10 helpers for Veiled."""

from .discord_compat import (
    DEFAULT_API_BASE_URL,
    DEFAULT_CDN_URL,
    DEFAULT_GATEWAY_URL,
    PatchResult,
    VeiledV10Client,
    patch_discord_py,
    verify_interaction_signature,
)

__all__ = (
    "DEFAULT_API_BASE_URL",
    "DEFAULT_CDN_URL",
    "DEFAULT_GATEWAY_URL",
    "PatchResult",
    "VeiledV10Client",
    "patch_discord_py",
    "verify_interaction_signature",
)
