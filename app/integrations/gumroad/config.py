"""Environment-driven Gumroad API configuration."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class GumroadConfig:
    access_token: str | None
    scopes: frozenset[str] = frozenset()

    @classmethod
    def from_env(cls) -> GumroadConfig:
        return cls(
            access_token=(os.getenv("GUMROAD_ACCESS_TOKEN") or "").strip() or None,
            scopes=frozenset(
                scope for scope in (os.getenv("GUMROAD_SCOPES") or "").split() if scope
            ),
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.access_token)
