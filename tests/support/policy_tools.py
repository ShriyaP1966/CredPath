"""DEV / TEST ONLY: build modified copies of a PolicyConfig (policies are immutable)."""

from __future__ import annotations

from typing import Any

from credpath.common.config import PolicyConfig


def tweak(policy: PolicyConfig, **sections: dict[str, Any]) -> PolicyConfig:
    """Return ``policy`` with fields replaced: ``tweak(p, warranty={"n_noise": 50})``."""
    update = {
        name: getattr(policy, name).model_copy(update=fields) for name, fields in sections.items()
    }
    return policy.model_copy(update=update)
