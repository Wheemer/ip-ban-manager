"""Exercise the Public Region Lock switch, sensors, and action responses."""

from unittest.mock import AsyncMock

import pytest
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError, Unauthorized

from custom_components.ip_ban_manager import panel, services
from custom_components.ip_ban_manager.const import DOMAIN
from custom_components.ip_ban_manager.region_rules import entry_public_region_settings

from .test_region_service import configured
from .test_setup import MockAdminUser, MockNonAdminUser, setup_ip_ban_manager


class _AllowEntityControl:
    """Let entity service calls reach the switch so its own admin check can run."""

    def check_entity(self, *_args, **_kwargs) -> bool:
        return True


class _NonAdminUser(MockNonAdminUser):
    permissions = _AllowEntityControl()


class _AdminUser(MockAdminUser):
    permissions = _AllowEntityControl()


SET_LOCK = services.SERVICE_SET_PUBLIC_REGION_LOCK
SET_REGIONS = services.SERVICE_SET_PUBLIC_REGION_LOCK_REGIONS
SWITCH_ID = "switch.ip_ban_manager_public_region_lock"
REGIONS_SENSOR = "sensor.ip_ban_manager_public_region_lock_regions"


async def call_response(hass, service, data=None, **kwargs):
    """Call an action and return its optional response payload."""
    return await hass.services.async_call(
        DOMAIN,
        service,
        data or {},
        blocking=True,
        return_response=True,
        **kwargs,
    )


@pytest.mark.asyncio
async def test_status_action_and_optional_responses(hass, monkeypatch):
    """The region sensor shows saved countries, and changes can return the result."""
    entry = await configured(hass, monkeypatch, enabled=True, rules={"NL": 2, "BE": 4})
    await hass.async_block_till_done()
    assert hass.states.get(REGIONS_SENSOR).state == "BE, NL"

    added = await call_response(hass, SET_REGIONS, {"regions": ["DE"], "mode": "add"})
    assert added["changed"] is True
    assert added["enabled"] is True
    assert added["regions"] == ["BE", "DE", "NL"]
    assert added["mode"] == "add"
    assert "DE" in added["rules"]

    unchanged = await call_response(
        hass, SET_REGIONS, {"regions": ["DE"], "mode": "add"}
    )
    assert unchanged["changed"] is False
    assert unchanged["regions"] == ["BE", "DE", "NL"]

    disabled = await call_response(hass, SET_LOCK, {"enabled": False})
    assert disabled == {
        "enabled": False,
        "regions": ["BE", "DE", "NL"],
        "rules": entry_public_region_settings(hass, entry)["public_region_rules"],
        "changed": True,
    }
    await hass.async_block_till_done()
    assert hass.states.get(REGIONS_SENSOR).state == "BE, DE, NL"


@pytest.mark.asyncio
async def test_region_actions_still_work_without_response(hass, monkeypatch):
    """Existing automations can keep calling the region actions with no response."""
    entry = await configured(hass, monkeypatch, enabled=True, rules={"NL": 2})
    await hass.services.async_call(
        DOMAIN, SET_REGIONS, {"regions": ["DE"], "mode": "add"}, blocking=True
    )
    await hass.services.async_call(DOMAIN, SET_LOCK, {"enabled": False}, blocking=True)
    settings = entry_public_region_settings(hass, entry)
    assert settings["public_region_enabled"] is False
    assert set(settings["public_region_rules"]) == {"NL", "DE"}


@pytest.mark.asyncio
async def test_switch_toggles_lock_and_keeps_regions(hass, monkeypatch):
    """The switch uses the same saved-region rules as the existing action."""
    entry = await configured(hass, monkeypatch, enabled=False, rules={"NL": 2})
    state = hass.states.get(SWITCH_ID)
    assert state is not None
    assert state.state == "off"

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": SWITCH_ID}, blocking=True
    )
    assert entry_public_region_settings(hass, entry) == {
        "public_region_enabled": True,
        "public_region_rules": {"NL": 2},
    }
    assert hass.states.get(SWITCH_ID).state == "on"

    await hass.services.async_call(DOMAIN, SET_LOCK, {"enabled": False}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(SWITCH_ID).state == "off"

    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": SWITCH_ID}, blocking=True
    )
    assert entry_public_region_settings(hass, entry)["public_region_rules"] == {"NL": 2}


@pytest.mark.asyncio
async def test_switch_refuses_enable_without_regions(hass, monkeypatch):
    """Turning the switch on cannot enable an empty lock."""
    await setup_ip_ban_manager(hass)
    monkeypatch.setattr(panel, "path_is_file", lambda _: True)
    monkeypatch.setattr(panel, "geoip_reader", lambda _: object())
    with pytest.raises(HomeAssistantError, match="Add at least one region"):
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": SWITCH_ID}, blocking=True
        )
    assert hass.states.get(SWITCH_ID).state == "off"


@pytest.mark.asyncio
async def test_switch_requires_admin_for_user_calls(hass, monkeypatch):
    """Signed-in non-admin users cannot toggle Public Region Lock."""
    await configured(hass, monkeypatch, enabled=False, rules={"NL": 2})
    hass.auth.async_get_user = AsyncMock(return_value=_NonAdminUser())
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            "switch",
            "turn_on",
            {"entity_id": SWITCH_ID},
            blocking=True,
            context=Context(user_id="non-admin-user"),
        )
    hass.auth.async_get_user = AsyncMock(return_value=_AdminUser())
    await hass.services.async_call(
        "switch",
        "turn_on",
        {"entity_id": SWITCH_ID},
        blocking=True,
        context=Context(user_id="admin-user"),
    )
    assert hass.states.get(SWITCH_ID).state == "on"
