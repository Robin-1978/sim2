from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..infra.storage.store import WorldStore


@dataclass(eq=False, repr=False)
class PlatformService:
    """A service bound to a single persisted world instance."""

    store: WorldStore
