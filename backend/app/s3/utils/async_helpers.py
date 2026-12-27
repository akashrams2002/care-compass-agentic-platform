"""
Care Compass - Minimal Async Boundary Helper
Allows agent I/O boundaries to await genuinely asynchronous providers (e.g., future Cloud SQL,
Google Maps, or Vertex AI clients) while remaining directly compatible with synchronous
in-memory mock clients during local testing without fake async wrappers or thread offloading.
"""

import inspect
from typing import Any, Awaitable, TypeVar, Union

T = TypeVar("T")


async def resolve_awaitable(result: Union[T, Awaitable[T]]) -> T:
    """
    Awaits `result` if it is awaitable; otherwise returns the value directly.
    """
    if inspect.isawaitable(result):
        return await result
    return result
