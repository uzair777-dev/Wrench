"""Setting type, scope, tier, spec and delta definitions for the settings registry.

Split out of settings_registry.py (audit F-15); settings_registry re-exports every name.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class SettingType(str, Enum):
    BOOL = "bool"
    INT = "int"
    STR = "str"
    CHOICE = "choice"
    PATH = "path"


class SettingScope(str, Enum):
    GLOBAL_ONLY = "global_only"
    REPO_OVERRIDABLE = "repo_overridable"


class SettingTier(str, Enum):
    NORMAL = "normal"  # Shown in Normal view (basic user-facing settings)
    ADVANCED = "advanced"  # Shown only in Advanced view (power-user / internals)


@dataclass(frozen=True)
class SettingSpec:
    key: str
    category: str
    label: str
    description: str
    setting_type: SettingType
    default: Any
    scope: SettingScope = SettingScope.REPO_OVERRIDABLE
    choices: tuple[str, ...] = ()
    min_value: int | None = None
    max_value: int | None = None
    parent_toggle_key: str | None = None
    tier: SettingTier = SettingTier.ADVANCED
    requires_restart: bool = False


@dataclass(frozen=True)
class SettingDelta:
    change_id: int
    timestamp: str
    repo_path: str | None
    key: str
    old_value: Any
    new_value: Any
    undone: bool = False
