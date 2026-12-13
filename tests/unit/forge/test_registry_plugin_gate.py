"""Regression tests for audit F-05: third-party entry-point plugin gate."""

from unittest.mock import MagicMock, patch

import pytest

from wrench.forge import registry


class _BuiltinAdapter:
    provider_id = "github"


class _ThirdPartyAdapter:
    provider_id = "acme"


def _ep(value: str, cls: type) -> MagicMock:
    ep = MagicMock()
    ep.value = value
    ep.load.return_value = cls
    return ep


@pytest.fixture(autouse=True)
def _clean_cache():
    registry.clear_adapter_cache()
    yield
    registry.clear_adapter_cache()


def test_third_party_not_loaded_when_disabled():
    builtin = _ep("wrench.forge.adapters.github:GitHubAdapter", _BuiltinAdapter)
    plugin = _ep("acme_forge.adapter:AcmeAdapter", _ThirdPartyAdapter)
    with (
        patch("wrench.forge.registry.entry_points", return_value=[builtin, plugin]),
        patch("wrench.forge.registry._third_party_plugins_allowed", return_value=False),
    ):
        adapters = registry.discover_adapters()
    assert set(adapters) == {"github"}
    builtin.load.assert_called_once()
    plugin.load.assert_not_called()  # third-party code must never execute


def test_third_party_loaded_when_enabled():
    builtin = _ep("wrench.forge.adapters.github:GitHubAdapter", _BuiltinAdapter)
    plugin = _ep("acme_forge.adapter:AcmeAdapter", _ThirdPartyAdapter)
    with (
        patch("wrench.forge.registry.entry_points", return_value=[builtin, plugin]),
        patch("wrench.forge.registry._third_party_plugins_allowed", return_value=True),
    ):
        adapters = registry.discover_adapters()
    assert set(adapters) == {"github", "acme"}


def test_setting_not_consulted_when_only_builtins_present():
    builtin = _ep("wrench.forge.adapters.github:GitHubAdapter", _BuiltinAdapter)
    with (
        patch("wrench.forge.registry.entry_points", return_value=[builtin]),
        patch("wrench.forge.registry._third_party_plugins_allowed") as gate,
    ):
        registry.discover_adapters()
    gate.assert_not_called()


def test_gate_fails_closed_when_setting_unreadable():
    with patch(
        "wrench.storage.settings_registry.get_settings_registry",
        side_effect=RuntimeError("db gone"),
    ):
        assert registry._third_party_plugins_allowed() is False


def test_gate_reads_setting_value():
    fake = MagicMock()
    fake.get_bool.return_value = False
    with patch("wrench.storage.settings_registry.get_settings_registry", return_value=fake):
        assert registry._third_party_plugins_allowed() is False
    fake.get_bool.assert_called_with("forge.allow_third_party_entrypoint_plugins")
